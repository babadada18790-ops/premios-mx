import { chromium } from 'playwright';
const b = await chromium.launch({args:['--no-sandbox']});
const p = await (await b.newContext({viewport:{width:390,height:844}})).newPage();
await p.goto('http://127.0.0.1:8123/bolsa-acumulada/', {waitUntil:'networkidle'});
const out = await p.evaluate(() => {
  const vw = window.innerWidth, res=[];
  document.querySelectorAll('*').forEach(el=>{
    const r = el.getBoundingClientRect();
    if (r.right > vw + 1 || r.left < -1) {
      res.push({tag: el.tagName, cls: el.className && String(el.className).slice(0,60), w: Math.round(r.width), left: Math.round(r.left), right: Math.round(r.right), txt: (el.textContent||'').trim().slice(0,40)});
    }
  });
  return res.slice(0,12);
});
console.log(JSON.stringify(out, null, 1));
await b.close();
