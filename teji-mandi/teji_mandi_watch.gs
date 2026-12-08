/**
 * Teji Mandi calls watcher for the desk dashboard (LilyGO T-Display-S3).
 *
 * Every 5 minutes (a time trigger) this script reads the "Teji Mandi Stocks Recommendation"
 * mails you send yourself (the body is the Live Calls JSON), picks out today's long, mid and
 * short term calls, and sends the stocks it hasn't sent before today to a private Adafruit IO
 * feed. The board reads that feed every minute, rings, and has Claude check each call.
 * The same mail can come several times a day with overlapping stocks: each stock goes to the
 * board once a day.
 *
 * Portfolio rebalance (critical): any mail with "Teji Mandi" and "Rebalance" in its subject, e.g.
 * "Teji Mandi Flagship Portfolio Rebalance Available - Execute Now", goes to the board as
 * "rebal|<subject>". The board sounds an alarm (also at night), strobes the LED ring, shows a red
 * screen and pushes an urgent notification to your phone. Each mail is sent once.
 * (Why the relay: the board's TLS library rejects Google's certificate.)
 *
 * Setup (one time, about 5 minutes):
 *  1. Make a free account at https://io.adafruit.com. Click the key icon
 *     ("My Key") and copy your Username and Active Key.
 *  2. Put them in AIO_USER and AIO_KEY below and press Save (Cmd+S).
 *  3. Pick "setup" in the toolbar and press Run. Allow the permissions it asks for.
 *     It creates the "teji" feed, sends today's calls from mails already in Gmail and
 *     starts the 5-minute check.
 *  4. On the board open http://<board-ip>:8080/teji, enter the same username and key, Save.
 *  5. Pick "sendTest" and press Run: the board should play the buy alert within a minute.
 *
 * To test the rebalance alarm: pick "sendRebalTest" and press Run.
 * To see what the script finds without sending anything: pick "testMe" and press Run.
 * To stop it: pick "stop" and press Run.
 */
const AIO_USER = 'your-adafruit-io-username';
const AIO_KEY = 'aio_your_key';
const FEED = 'teji';
const SENDER = 'your-gmail@example.com';      // the address the recommendation mails come from
const SUBJECT = 'Teji Mandi Stocks Recommendation';
const QUERY = 'from:' + SENDER + ' subject:"' + SUBJECT + '" newer_than:2d';
const REBAL_QUERY = 'subject:"Teji Mandi" subject:rebalance newer_than:1d';
const REBAL_MAX_AGE_H = 12;                        // older rebalance mails don't ring
const TZ = 'Asia/Kolkata';                         // the call dates in the mails are Indian time

/** Runs every 5 minutes: send today's calls not sent yet. */
function checkMail() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(30000)) return;                // a run is still going
  try {
    checkRebalance_();                             // the critical one first
    const props = PropertiesService.getScriptProperties();
    const today = Utilities.formatDate(new Date(), TZ, 'yyyy-MM-dd');
    let sent = JSON.parse(props.getProperty('sent') || '{}');     // {day, syms: [...]}
    if (sent.day !== today) sent = { day: today, syms: [] };
    const done = JSON.parse(props.getProperty('doneMsgs') || '[]');

    const mails = todaysMails_().filter(function (m) { return done.indexOf(m.getId()) < 0; });
    mails.forEach(function (m) {                   // oldest first
      const calls = parseCalls_(bodyText_(m)).filter(function (c) {
        return c.today && sent.syms.indexOf(c.sym) < 0;
      });
      if (calls.length) {
        publishCalls_(calls);                      // throws on failure: retried in 5 minutes
        calls.forEach(function (c) { sent.syms.push(c.sym); });
        props.setProperty('sent', JSON.stringify(sent));
        Logger.log('Sent ' + calls.map(function (c) { return c.sym; }).join(', '));
      }
      done.unshift(m.getId());
      props.setProperty('doneMsgs', JSON.stringify(done.slice(0, 60)));
    });
  } finally {
    lock.releaseLock();
  }
}

/** Rebalance mails not sent yet: one "rebal|<subject>" feed entry each. */
function checkRebalance_() {
  const props = PropertiesService.getScriptProperties();
  const done = JSON.parse(props.getProperty('rebalMsgs') || '[]');
  rebalMails_().forEach(function (m) {
    if (done.indexOf(m.getId()) >= 0) return;
    if (Date.now() - m.getDate().getTime() < REBAL_MAX_AGE_H * 3600 * 1000) {
      publish_('rebal|' + clean_(m.getSubject()).slice(0, 180));   // throws on failure: retried in 5 minutes
      Logger.log('Sent rebalance alert: ' + m.getSubject());
    }
    done.unshift(m.getId());
    props.setProperty('rebalMsgs', JSON.stringify(done.slice(0, 40)));
  });
}

/** Mails from the last day whose subject has both "Teji Mandi" and "Rebalance", oldest first. */
function rebalMails_() {
  const out = [];
  GmailApp.search(REBAL_QUERY, 0, 10).forEach(function (thread) {
    thread.getMessages().forEach(function (m) {
      const sub = (m.getSubject() || '').toLowerCase();
      if (sub.indexOf('teji mandi') >= 0 && sub.indexOf('rebalance') >= 0) out.push(m);
    });
  });
  out.sort(function (a, b) { return a.getDate() - b.getDate(); });
  return out;
}

/** Run once: create the feed and start the 5-minute check. */
function setup() {
  stop();
  createFeed_();
  const props = PropertiesService.getScriptProperties();
  ['seen', 'since'].forEach(function (k) { props.deleteProperty(k); });   // from the old version
  ScriptApp.newTrigger('checkMail').timeBased().everyMinutes(5).create();
  checkMail();                                     // today's calls already in Gmail
  Logger.log('Watching. Feed: ' + AIO_USER + '/' + FEED);
}

/** Run to stop the 5-minute check. */
function stop() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'checkMail') ScriptApp.deleteTrigger(t);
  });
}

/** Run to send a test alert to the board (rings only; nothing goes to Claude). */
function sendTest() {
  publish_('buy|TEST - Test alert from the Apps Script');
  Logger.log('Sent. The board should ring within a minute.');
}

/** Run to test the critical rebalance alert (alarm, LED strobe, red screen, phone push). */
function sendRebalTest() {
  publish_('rebal|TEST - Teji Mandi Flagship Portfolio Rebalance Available - Execute Now');
  Logger.log('Sent. The board should sound the rebalance alarm within a minute.');
}

/** Run to see what the script finds in Gmail (sends nothing). */
function testMe() {
  const rdone = JSON.parse(PropertiesService.getScriptProperties().getProperty('rebalMsgs') || '[]');
  rebalMails_().forEach(function (m) {
    Logger.log('REBALANCE ' + (rdone.indexOf(m.getId()) >= 0 ? '(sent) ' : '(not sent yet) ') +
               m.getDate() + ' ' + m.getSubject());
  });
  const sent = JSON.parse(PropertiesService.getScriptProperties().getProperty('sent') || '{}');
  Logger.log('Already sent today (' + (sent.day || '-') + '): ' + (sent.syms || []).join(', '));
  todaysMails_().forEach(function (m) {
    Logger.log(m.getDate() + ' ' + m.getSubject());
    parseCalls_(bodyText_(m)).forEach(function (c) {
      Logger.log('  ' + (c.today ? 'TODAY ' : 'old   ') + c.sym + ' (' + c.name + ') ' + c.terms + ' ' +
                 c.up + '% ' + c.date + ' ' + c.time);
    });
  });
}

/** The recommendation mails from the last two days, oldest first. */
function todaysMails_() {
  const out = [];
  GmailApp.search(QUERY, 0, 20).forEach(function (thread) {
    thread.getMessages().forEach(function (m) {
      if (m.getFrom().toLowerCase().indexOf(SENDER) < 0) return;
      if ((m.getSubject() || '').toLowerCase().indexOf(SUBJECT.toLowerCase()) < 0) return;
      out.push(m);
    });
  });
  out.sort(function (a, b) { return a.getDate() - b.getDate(); });
  return out;
}

function bodyText_(m) {
  let t = m.getPlainBody() || '';
  if (t.indexOf('Call date') < 0) {                // only an HTML part: strip the tags
    t = (m.getBody() || '').replace(/<[^>]*>/g, ' ').replace(/&quot;/g, '"').replace(/&amp;/g, '&')
      .replace(/&#39;/g, "'").replace(/&nbsp;/g, ' ');
  }
  return t;
}

/**
 * The mail body is one or more JSON objects (one per tab: Long Term, Mid Term, Short Term).
 * Each call is a value like "Open\nMidcap Spotlight\nTI\nTilaknagar Inds.\nUpside\n+39.49%\nCall date: 30 Nov, 09:22 AM".
 * Returns [{sym, name, terms ('L', 'M', 'S' or a mix), up ('+39.49'), date, time, today}], one per stock.
 */
function parseCalls_(text) {
  const now = new Date();
  const todayD = Number(Utilities.formatDate(now, TZ, 'd'));
  const todayM = Utilities.formatDate(now, TZ, 'MMM').toLowerCase();
  const bySym = {};
  const order = [];
  let objN = 0;
  text.replace(/\r?\n/g, ' ').split('{').forEach(function (chunk) {
    const strings = [];
    const re = /"((?:[^"\\]|\\.)*)"/g;
    let mm;
    while ((mm = re.exec(chunk)) !== null) strings.push(decode_(mm[1]));
    if (!strings.length) return;
    objN++;
    // which tab: from its description ("Long term investment calls with 12 months holding period", ...)
    let term = '';
    strings.forEach(function (s) {
      if (term || s.length < 25 || s.indexOf('\n') >= 0) return;
      if (/long term|12 months?/i.test(s)) term = 'L';
      else if (/short.?term|days/i.test(s)) term = 'S';
      else if (/month/i.test(s)) term = 'M';
    });
    if (!term) term = ['L', 'M', 'S'][objN - 1] || '';          // the tabs come in this order
    strings.forEach(function (s) {
      const c = parseCard_(s);
      if (!c) return;
      c.today = c.day === todayD && c.mon === todayM;
      const old = bySym[c.sym];
      if (old) {
        if (old.terms.indexOf(term) < 0) old.terms += term;
        old.today = old.today || c.today;
        return;
      }
      c.terms = term;
      bySym[c.sym] = c;
      order.push(c.sym);
    });
  });
  return order.map(function (s) { return bySym[s]; });
}

function decode_(s) {
  try { return JSON.parse('"' + s + '"'); } catch (e) {
    return s.replace(/\\u000a/gi, '\n').replace(/\\n/g, '\n').replace(/\\"/g, '"');
  }
}

function parseCard_(s) {
  if (s.indexOf('Call date') < 0) return null;
  const lines = s.split('\n').map(function (x) { return x.trim(); }).filter(String);
  if (!/^open$/i.test(lines[0] || '')) return null;               // closed calls don't count
  let u = -1;
  for (let i = 0; i < lines.length; i++) if (/^(upside|downside)$/i.test(lines[i])) { u = i; break; }
  if (u < 2) return null;
  const sym = lines[u - 2].toUpperCase();
  if (!/^[A-Z0-9&\-]{1,20}$/.test(sym)) return null;
  let up = (lines[u + 1] || '').replace(/[^0-9.+\-]/g, '');
  if (/^downside$/i.test(lines[u]) && up.charAt(0) !== '-') up = '-' + up.replace('+', '');
  const dm = s.match(/Call date:\s*(\d{1,2})\s+([A-Za-z]{3})[A-Za-z]*,?\s*(\d{1,2}:\d{2}\s*[AP]M)?/i);
  if (!dm) return null;
  return {
    sym: sym, name: lines[u - 1], up: up, day: Number(dm[1]), mon: dm[2].toLowerCase(),
    date: dm[1] + ' ' + dm[2], time: (dm[3] || '').replace(/\s+/g, ' ')
  };
}

/** One feed entry "calls|SYM~Name~terms~upside~time;..." (split if it gets long). */
function publishCalls_(calls) {
  const parts = calls.map(function (c) {
    return [c.sym, clean_(c.name).slice(0, 30), c.terms, c.up, c.time].join('~');
  });
  let batch = [];
  parts.forEach(function (p) {
    if (batch.length && (batch.join(';').length + p.length > 800)) { publish_('calls|' + batch.join(';')); batch = []; }
    batch.push(p);
  });
  if (batch.length) publish_('calls|' + batch.join(';'));
}

function clean_(s) {
  return String(s).replace(/[~;|]/g, ' ').replace(/[^\x20-\x7e]/g, ' ').replace(/\s+/g, ' ').trim();
}

function aio_(path, body) {
  return UrlFetchApp.fetch('https://io.adafruit.com/api/v2/' + AIO_USER + path, {
    method: 'post',
    contentType: 'application/json',
    headers: { 'X-AIO-Key': AIO_KEY },
    muteHttpExceptions: true,
    payload: JSON.stringify(body)
  });
}

function createFeed_() {
  const r = aio_('/feeds', { feed: { name: FEED, key: FEED } });
  const c = r.getResponseCode();
  if (c === 401 || c === 403) throw new Error('Adafruit IO refused the username / key: ' + r.getContentText());
  // 200/201 = created; 400/422 = it already exists
}

function publish_(value) {
  const r = aio_('/feeds/' + FEED + '/data', { value: value });
  const c = r.getResponseCode();
  if (c !== 200 && c !== 201) throw new Error('Adafruit IO HTTP ' + c + ': ' + r.getContentText());
}
