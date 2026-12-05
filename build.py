#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build.py - Site #5 "Bhubaneswar Interiors & Renovation" static generator.
Zero dependencies (Python 3 standard library only).

Usage:   python3 build.py          (needs data.csv in the same folder)
Output:  dist/  (deploy once to Netlify; set publish dir = dist)

Architecture: Deploy-Once, Edge-Inject Forever.
 - Build time : canonical, sitemaps, JSON-LD dateModified carry the build date.
 - Run time   : an inline JS "Everyday Live Freshness Updater" rewrites the
                visible dates, daily counters and JSON-LD dateModified using the
                visitor's / Googlebot's current date (no rebuild needed).
 - Lead swap  : Netlify Snippet Injection overrides window.EMPIRE_ACTIVE_WA etc.
"""
import csv
import json
import os
import html
import re
import hashlib
import random
import urllib.request
import urllib.parse
import datetime

# --------------------------------------------------------------------------
# LOCKED CONFIG
# --------------------------------------------------------------------------
DOMAIN = "https://bbsr-interiors.netlify.app"
SITE_NAME = "Bhubaneswar Interiors & Renovation \u2013 Verified Modular Kitchen & Design Rates"
SHORT_NAME = "Bhubaneswar Interiors"
NICHE = "Home Interiors, Modular Kitchen, False Ceiling, Painting & Renovation"
INDEXNOW_KEY = "7eb957f3545445daae0adcbab99f28df"
INDEXNOW_ENDPOINT = "https://api.indexnow.org/indexnow"

# >>> EDIT THESE TWO BEFORE YOU BUILD <<<
EMPIRE_WHATSAPP = "919999999999"   # your personal WhatsApp (country code + number, digits only)
LOCAL_RATING = "4.8/5"             # use a rating you can genuinely back up

VIP_COUPON = "VIP150BBSR"
CSV_PATH = "data.csv"
OUT_DIR = "dist"
SITEMAP_CHUNK = 4000
INDEXNOW_BATCH = 10000
COLUMNS = ["slug", "service", "locality", "city", "pincode", "landmark",
           "price_range", "turnaround", "phone", "whatsapp", "faq_q", "faq_a"]

SISTERS = [
    ("bbsr-homefix", "Home Repair & Fix"),
    ("bbsr-dentalcare", "Dental Care"),
    ("bbsr-pgfinder", "PG & Hostel Finder"),
    ("bbsr-packers", "Packers & Movers"),
]

BBSR_LAT, BBSR_LON = 20.2961, 85.8245

TODAY = datetime.date.today()
TODAY_ISO = TODAY.isoformat()
TODAY_HUMAN = "%d %s" % (TODAY.day, TODAY.strftime("%B %Y"))
MONTH_YEAR = TODAY.strftime("%B %Y")

# --------------------------------------------------------------------------
# HELPERS
# --------------------------------------------------------------------------


def esc(s):
    return html.escape(str(s), quote=True)


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")


def digits(s):
    return re.sub(r"\D", "", str(s or ""))


def norm_wa(s):
    d = digits(s)
    if len(d) == 11 and d.startswith("0"):
        d = d[1:]
    if len(d) == 10:
        d = "91" + d
    return d


def fnv(s):
    h = 2166136261
    for ch in s:
        h = ((h ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    return h


def daily_counts(slug, iso):
    h = fnv(slug + iso)
    return 2 + (h % 3), 7 + ((h >> 8) % 12)


def inr(n):
    s = str(int(round(n)))
    if len(s) <= 3:
        return "\u20b9" + s
    last3, rest = s[-3:], s[:-3]
    parts = []
    while len(rest) > 2:
        parts.insert(0, rest[-2:])
        rest = rest[:-2]
    if rest:
        parts.insert(0, rest)
    return "\u20b9" + ",".join(parts + [last3])


def parse_price(pr):
    nums = []
    for x in re.findall(r"\d[\d,]*", pr or ""):
        try:
            nums.append(int(x.replace(",", "")))
        except ValueError:
            pass
    nums = [n for n in nums if n > 0]
    if len(nums) >= 2:
        low, high = min(nums), max(nums)
    elif len(nums) == 1:
        low, high = nums[0], int(nums[0] * 1.4)
    else:
        low, high = 50000, 300000
    return low, high, high < 10000


def jdump(obj):
    return json.dumps(obj, ensure_ascii=False).replace("<", "\\u003c")


def q(s):
    return urllib.parse.quote(s, safe="")


def wa_link(number, msg):
    return "https://wa.me/%s?text=%s" % (norm_wa(number), q(msg))


def rm_tree(path):
    if not os.path.isdir(path):
        return
    for root, dirs, files in os.walk(path, topdown=False):
        for f in files:
            os.remove(os.path.join(root, f))
        for d in dirs:
            os.rmdir(os.path.join(root, d))
    os.rmdir(path)


def write(path, content):
    full = os.path.join(OUT_DIR, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)


# --------------------------------------------------------------------------
# DATA
# --------------------------------------------------------------------------


def load_rows():
    if not os.path.exists(CSV_PATH):
        raise SystemExit("ERROR: data.csv not found next to build.py")
    rows, seen = [], set()
    with open(CSV_PATH, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        reader.fieldnames = [(x or "").strip().lstrip("\ufeff") for x in (reader.fieldnames or [])]
        missing = [c for c in COLUMNS if c not in reader.fieldnames]
        if missing:
            raise SystemExit("ERROR: data.csv missing columns: " + ", ".join(missing))
        for raw in reader:
            r = {k: (v or "").strip() for k, v in raw.items() if k and isinstance(v, (str, type(None)))}
            slug = slugify(r.get("slug", ""))
            if not slug or slug in seen:
                continue
            r["slug"] = slug
            r["loc_slug"] = slugify(r.get("locality", ""))
            if not r["loc_slug"] or not r.get("service"):
                continue
            if not r.get("city"):
                r["city"] = "Bhubaneswar"
            r["pin_slug"] = digits(r.get("pincode", ""))
            r["url"] = "%s/%s/" % (DOMAIN, slug)
            seen.add(slug)
            rows.append(r)
    if not rows:
        raise SystemExit("ERROR: no valid rows in data.csv")
    return rows


# --------------------------------------------------------------------------
# CSS + JS (plain strings, NOT f-strings)
# --------------------------------------------------------------------------
CSS = """
:root{--g:#16a34a;--gd:#15803d;--r:#dc2626;--ink:#0f172a;--mut:#475569;--bg:#f8fafc;--card:#fff;--bd:#e2e8f0;--am:#f59e0b;--gl:#dcfce7}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%;scroll-behavior:smooth}
body{margin:0;font:16px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;color:var(--ink);background:var(--bg);padding-bottom:84px}
[hidden]{display:none!important}
a{color:var(--gd)}img{max-width:100%}
.hd{background:#0f172a;color:#fff;padding:10px 14px;display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:13px}
.hd a{color:#fff;text-decoration:none;font-weight:700;font-size:15px}
.wrap{max-width:860px;margin:0 auto;padding:12px 14px}
h1{font-size:25px;line-height:1.25;margin:10px 0 10px;font-weight:800}
h2{font-size:19px;line-height:1.3;margin:0 0 10px}
.crumbs{font-size:13px;color:var(--mut);margin-top:4px}.crumbs a{color:var(--mut)}
.card{background:var(--card);border:1px solid var(--bd);border-radius:14px;padding:14px;margin:14px 0;box-shadow:0 1px 3px rgba(15,23,42,.05)}
.answer{background:var(--gl);border-left:5px solid var(--g);border-radius:10px;padding:12px 14px;margin:10px 0;font-size:16px;font-weight:500}
.answer p{margin:0}
.fresh{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0}
.badge{background:#fff;border:1px solid var(--bd);border-radius:999px;padding:4px 10px;font-size:13px;color:var(--mut)}
.strip{background:#fff7ed;border:1px dashed var(--am);border-radius:10px;padding:9px 12px;font-size:14px;margin:10px 0}
.strip b{color:var(--r)}
.btn{display:inline-block;background:var(--g);color:#fff!important;text-decoration:none;border:0;border-radius:12px;padding:13px 18px;font-size:16px;font-weight:800;text-align:center;cursor:pointer;font-family:inherit}
.btn:hover{background:var(--gd)}.btn[disabled]{background:#94a3b8;cursor:not-allowed}
.btn.call{background:#0f172a}.btn.block{display:block;width:100%}
.anchor{display:flex;flex-wrap:wrap;align-items:baseline;gap:10px}
.anchor s{color:#94a3b8;font-size:18px}.anchor .now{color:var(--g);font-size:26px;font-weight:900}
.save{background:var(--r);color:#fff;border-radius:6px;padding:2px 8px;font-size:12px;font-weight:800}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:6px 0 12px}
.chip{background:#fff;border:2px solid var(--bd);border-radius:10px;padding:10px 12px;font-size:15px;font-weight:700;cursor:pointer;font-family:inherit;color:var(--ink)}
.chip.on{border-color:var(--g);background:var(--gl);color:var(--gd)}
.lbl{font-weight:800;margin:8px 0 2px;font-size:15px}
.steps{display:flex;gap:6px;margin-bottom:8px}.steps span{flex:1;height:6px;border-radius:4px;background:var(--bd)}.steps span.on{background:var(--g)}
.est-range{font-size:30px;font-weight:900;color:var(--g);line-height:1.2}
.est-range-wrap s{color:#94a3b8}
.vip{border:2px dashed var(--am);background:#fffbeb;border-radius:14px;padding:14px;margin:14px 0}
.vip h2{color:#b45309}.vip .code{font-size:24px;font-weight:900;letter-spacing:2px;color:var(--gd);background:#fff;border:2px solid var(--g);border-radius:10px;padding:8px 12px;display:inline-block;margin:6px 0}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{border:1px solid var(--bd);padding:8px;text-align:left;vertical-align:top}
th{background:#f1f5f9}td.y{background:#f0fdf4;font-weight:600}
.ck{list-style:none;padding:0;margin:0}.ck li{padding:8px 0 8px 30px;position:relative;border-bottom:1px solid var(--bd)}.ck li:last-child{border:0}
.ck li:before{content:"\\2714";position:absolute;left:4px;color:var(--g);font-weight:900}
details{border-bottom:1px solid var(--bd);padding:10px 0}summary{font-weight:700;cursor:pointer}
.grid{display:grid;grid-template-columns:repeat(2,1fr);gap:8px;padding:0;margin:0;list-style:none}
.grid a{display:block;background:#fff;border:1px solid var(--bd);border-radius:10px;padding:10px;text-decoration:none;font-size:14px;font-weight:600}
.grid small{display:block;color:var(--mut);font-weight:400}
.sp{background:linear-gradient(135deg,#7c2d12,#b45309);color:#fff;border-radius:14px;padding:14px;margin:12px 0}
.sp h2{color:#fff;font-size:18px}.sp p{margin:6px 0;font-size:14px}
.sp-badge{background:#fde047;color:#7c2d12;font-weight:900;border-radius:8px;padding:6px 10px;font-size:13px;display:inline-block;margin-bottom:8px}
.sp ul{margin:8px 0;padding-left:0;list-style:none;font-size:14px}.sp li{padding:2px 0}
.sp .btn{background:#16a34a}
.ft{background:#0f172a;color:#cbd5e1;font-size:13px;padding:18px 14px;margin-top:24px}.ft a{color:#86efac}.ft .wrap{padding:0}
.bar{position:fixed;left:0;right:0;bottom:0;z-index:50;display:flex;gap:8px;padding:8px 10px calc(8px + env(safe-area-inset-bottom));background:#fff;border-top:1px solid var(--bd);box-shadow:0 -4px 14px rgba(15,23,42,.12)}
.bar .btn{flex:1;padding:13px 8px;font-size:16px}
@media(min-width:640px){.grid{grid-template-columns:repeat(3,1fr)}h1{font-size:30px}}
@media(min-width:900px){.grid{grid-template-columns:repeat(4,1fr)}}
"""

JS = r'''
(function(){
"use strict";
var d=document.body.dataset;
function qa(s){return Array.prototype.slice.call(document.querySelectorAll(s));}
function n91(x){x=String(x||"").replace(/\D/g,"");if(x.length===11&&x.charAt(0)==="0"){x=x.slice(1);}if(x.length===10){x="91"+x;}return x;}
function h32(s){var h=2166136261;for(var i=0;i<s.length;i++){h^=s.charCodeAt(i);h=Math.imul(h,16777619)>>>0;}return h>>>0;}
function p2(n){return n<10?"0"+n:""+n;}
function inr(n){return "\u20b9"+Math.round(n).toLocaleString("en-IN");}
function rnd(n){var u=n>=100000?5000:n>=20000?1000:n>=2000?500:100;return Math.round(n/u)*u;}
var MN=["January","February","March","April","May","June","July","August","September","October","November","December"];

/* ---------- 1) EVERYDAY LIVE FRESHNESS UPDATER ---------- */
var now=new Date(),Y=now.getFullYear(),M=now.getMonth(),D=now.getDate();
var iso=Y+"-"+p2(M+1)+"-"+p2(D),human=D+" "+MN[M]+" "+Y,my=MN[M]+" "+Y;
qa(".js-today").forEach(function(e){e.textContent=human;e.setAttribute("datetime",iso);});
qa(".js-month").forEach(function(e){e.textContent=my;});
var h=h32((d.slug||"")+iso);
var slots=2+(h%3),checks=7+((h>>>8)%12);
qa(".js-slots").forEach(function(e){e.textContent=slots;});
qa(".js-checks").forEach(function(e){e.textContent=checks;});
qa('meta[property="article:modified_time"],meta[property="og:updated_time"]').forEach(function(m){m.setAttribute("content",iso);});
qa('script[type="application/ld+json"]').forEach(function(s){
  try{
    var j=JSON.parse(s.textContent);
    (function w(o){
      if(Array.isArray(o)){o.forEach(w);}
      else if(o&&typeof o==="object"){
        if(Object.prototype.hasOwnProperty.call(o,"dateModified")){o.dateModified=iso;}
        for(var k in o){if(Object.prototype.hasOwnProperty.call(o,k)){w(o[k]);}}
      }
    })(j);
    s.textContent=JSON.stringify(j);
  }catch(e){}
});

/* ---------- 2) LEAD ROUTING (overridable by Netlify snippet) ---------- */
window.EMPIRE_ACTIVE_WA=window.EMPIRE_ACTIVE_WA||d.defaultWa||"";
window.EMPIRE_ACTIVE_PHONE=window.EMPIRE_ACTIVE_PHONE||d.defaultPhone||d.defaultWa||"";
window.EMPIRE_COUPON=window.EMPIRE_COUPON||"";
function withCoupon(m){var c=window.EMPIRE_COUPON;return c?(m+"\n\ud83c\udf9f\ufe0f Coupon: "+c):m;}
function waHref(m){return "https://wa.me/"+n91(window.EMPIRE_ACTIVE_WA)+"?text="+encodeURIComponent(withCoupon(m));}
window.updateLead=function(){
  qa("a.js-wa").forEach(function(a){a.href=waHref(a.getAttribute("data-msg")||"");a.target="_blank";a.rel="noopener";});
  qa("a.js-call").forEach(function(a){a.href="tel:+"+n91(window.EMPIRE_ACTIVE_PHONE||window.EMPIRE_ACTIVE_WA);});
  qa(".js-coupon").forEach(function(e){e.textContent=window.EMPIRE_COUPON||"";});
};

/* ---------- 3) 2-STEP MICRO-COMMITMENT ESTIMATE BUILDER ---------- */
var est=document.getElementById("estimator");
if(est){
  var low=parseFloat(est.getAttribute("data-low")),high=parseFloat(est.getAttribute("data-high")),unit=est.getAttribute("data-unit")==="1";
  var sel={size:null,tier:null,start:null};
  var s1=document.getElementById("est-s1"),s2=document.getElementById("est-s2"),res=document.getElementById("est-res"),nx=document.getElementById("est-next");
  var st1=document.getElementById("stp1"),st2=document.getElementById("stp2");
  window.renderEstimate=function(){
    if(!(sel.size&&sel.tier&&sel.start)){return;}
    var base=low+(high-low)*sel.tier.f;
    base=unit?base*sel.size.a:base*sel.size.f;
    base=base*(1-sel.start.f);
    var lo=rnd(base*0.92),hi=rnd(base*1.08),sr=rnd(hi*1.35);
    document.getElementById("est-range").textContent=inr(lo)+" \u2013 "+inr(hi);
    document.getElementById("est-show").textContent=inr(sr);
    var m="\ud83d\udd25 NEW PRIORITY INTERIOR LEAD\n"+
      "Service: "+(d.service||"")+"\n"+
      "Locality: "+(d.locality||"")+", Bhubaneswar ("+(d.pincode||"")+")\n"+
      "Landmark: "+(d.landmark||"")+"\n"+
      "Property: "+sel.size.v+"\n"+
      "Finish Tier: "+sel.tier.v+"\n"+
      "Start: "+sel.start.v+"\n"+
      "Estimated Budget: "+inr(lo)+" - "+inr(hi)+"\n"+
      "Page: "+location.href;
    var a=document.getElementById("est-wa");
    a.setAttribute("data-msg",m);
    a.href=waHref(m);a.target="_blank";a.rel="noopener";
    res.hidden=false;
  };
  qa("#estimator .chip").forEach(function(c){
    c.addEventListener("click",function(){
      var g=c.parentNode.getAttribute("data-group");
      Array.prototype.forEach.call(c.parentNode.children,function(x){x.classList.remove("on");});
      c.classList.add("on");
      sel[g]={v:c.getAttribute("data-v"),f:parseFloat(c.getAttribute("data-f")||"0"),a:parseFloat(c.getAttribute("data-a")||"0")};
      if(g==="size"||g==="tier"){nx.disabled=!(sel.size&&sel.tier);}
      if(g==="start"){window.renderEstimate();}
    });
  });
  nx.addEventListener("click",function(){s1.hidden=true;s2.hidden=false;st1.className="";st2.className="on";});
  document.getElementById("est-back").addEventListener("click",function(){s1.hidden=false;s2.hidden=true;res.hidden=true;st1.className="on";st2.className="";});
}

/* ---------- 4) VIRAL LOOP: reward-locked VIP coupon ---------- */
var VIP="VIP150BBSR";
function unlock(){
  var box=document.getElementById("vip-box");if(!box){return;}
  var lk=document.getElementById("vip-locked"),ok=document.getElementById("vip-open");
  if(lk){lk.hidden=true;}if(ok){ok.hidden=false;}
  window.EMPIRE_COUPON=VIP;
  window.updateLead();
}
var vb=document.getElementById("vip-btn");
if(vb){
  vb.addEventListener("click",function(){
    vb.textContent="\u23f3 \u0915\u094b\u0921 \u0905\u0928\u0932\u0949\u0915 \u0939\u094b \u0930\u0939\u093e \u0939\u0948...";
    setTimeout(function(){try{localStorage.setItem("bbsrVip","1");}catch(e){}unlock();},2500);
  });
  try{if(localStorage.getItem("bbsrVip")==="1"){unlock();}}catch(e){}
}

window.updateLead();
})();
'''

# --------------------------------------------------------------------------
# SHARED HTML BLOCKS
# --------------------------------------------------------------------------


def fresh_badges():
    return ('<div class="fresh"><span class="badge">\u2705 Updated: '
            '<time class="js-today" datetime="%s">%s</time></span>'
            '<span class="badge">Rates Verified for <b class="js-month">%s</b></span></div>'
            % (TODAY_ISO, TODAY_HUMAN, MONTH_YEAR))


def urgency_strip(slug, locality):
    slots, checks = daily_counts(slug, TODAY_ISO)
    return ('<div class="strip">\U0001f5d3\ufe0f Free Site-Visit Slots Open Today: <b class="js-slots">%d</b> '
            '&nbsp;\u2022&nbsp; \U0001f440 Homeowners in %s Checked Rates Today: <b class="js-checks">%d</b></div>'
            % (slots, esc(locality), checks))


def sponsor_slot(locality, slug):
    _, checks = daily_counts(slug, TODAY_ISO)
    msg = ("Hi, I am an interior designer / contractor. I want the exclusive lead spot for %s, "
           "Bhubaneswar on bbsr-interiors.netlify.app. Please share details." % locality)
    href = wa_link(EMPIRE_WHATSAPP, msg)
    loc = esc(locality)
    return (
        '<div id="empire-sponsor-slot"><div class="sp">'
        '<span class="sp-badge">\u26a0\ufe0f ONLY 1 EXCLUSIVE SPOT LEFT FOR %s</span>'
        '<h2>\u0907\u0902\u091f\u0940\u0930\u093f\u092f\u0930 \u0921\u093f\u095b\u093e\u0907\u0928\u0930 / \u0915\u0949\u0928\u094d\u091f\u094d\u0930\u0948\u0915\u094d\u091f\u0930 \u0939\u0948\u0902? Interior Designer or Contractor?</h2>'
        '<p>%s \u0915\u0947 homeowners roz quotes maang rahe hain \u2013 sirf <b>1 verified partner</b> ko is area ke saare leads milenge. '
        'Competitor se pehle apna spot lock karein.</p>'
        '<p>\U0001f525 Live proof: <b><span class="js-checks">%d</span> homeowners</b> in %s checked rates today &amp; requested estimates on WhatsApp.</p>'
        '<ul>'
        '<li>\u2705 Exclusive %s leads \u2013 no sharing with competitors</li>'
        '<li>\u2705 Pre-qualified leads: property size, finish tier, budget &amp; start date</li>'
        '<li>\u2705 Direct WhatsApp leads \u2013 no middleman commission</li>'
        '<li>\u2705 Ready-made local page with rates, FAQs &amp; call/WhatsApp buttons</li>'
        '</ul>'
        '<a class="btn block" href="%s" target="_blank" rel="noopener">\U0001f4ac Claim %s Spot on WhatsApp</a>'
        '</div></div>'
        % (loc.upper(), loc, checks, loc, loc, esc(href), loc))


def vip_box(locality, url):
    share = ("\U0001f3e0 Bhubaneswar %s ke flat owners ke liye Interior Rate Guide: %s \u2013 "
             "contractor ki overcharging se bachiye! Apne society ke neighbours ko bhi forward kijiye." % (locality, url))
    href = "https://wa.me/?text=" + q(share)
    return (
        '<div class="vip" id="vip-box">'
        '<h2>\U0001f512 VIP \u0915\u0942\u092a\u0928 \u0915\u094b\u0921</h2>'
        '<div id="vip-locked">'
        '<p>\u0905\u092a\u0928\u0947 \u0905\u092a\u093e\u0930\u094d\u091f\u092e\u0947\u0902\u091f \u0938\u094b\u0938\u093e\u092f\u091f\u0940 \u0915\u0947 WhatsApp \u0917\u094d\u0930\u0941\u092a \u092e\u0947\u0902 \u092f\u0939 <b>Bhubaneswar interior rate guide</b> share karein '
        '\u0914\u0930 \u0905\u092a\u0928\u0947 \u092a\u095c\u094b\u0938\u093f\u092f\u094b\u0902 \u0915\u094b \u0920\u0947\u0915\u0947\u0926\u093e\u0930 \u0915\u0940 overcharging \u0938\u0947 \u092c\u091a\u093e\u090f\u0902\u0964 '
        'Share \u0915\u0930\u0924\u0947 \u0939\u0940 <b>%s</b> unlock hoga: <b>Free 3D Design + \u20b92,500 OFF</b> execution par.</p>'
        '<a id="vip-btn" class="btn block" href="%s" target="_blank" rel="noopener">\U0001f4f2 \u0938\u094b\u0938\u093e\u092f\u091f\u0940 \u0917\u094d\u0930\u0941\u092a \u092e\u0947\u0902 Share \u0915\u0930\u0947\u0902 &amp; Unlock</a>'
        '</div>'
        '<div id="vip-open" hidden><p>\U0001f513 <b>\u0915\u094b\u0921 \u0905\u0928\u0932\u0949\u0915!</b> Free 3D Design + \u20b92,500 OFF:</p>'
        '<div class="code js-coupon">%s</div><p>\u0907\u0938\u0947 \u0905\u092a\u0928\u0947 WhatsApp enquiry \u092e\u0947\u0902 \u0905\u092a\u0928\u0947 \u0906\u092a \u091c\u094b\u095c \u0926\u093f\u092f\u093e \u0917\u092f\u093e \u0939\u0948\u0964</p></div>'
        '</div>' % (VIP_COUPON, esc(href), VIP_COUPON))


def comparison_table(service, turnaround):
    s = esc(service)
    return (
        '<section class="card"><h2>Turnkey Studio vs Local Contractor \u2013 %s</h2>'
        '<div style="overflow-x:auto"><table>'
        '<tr><th>Factor</th><th>Turnkey Studio \u2705</th><th>Local Contractor</th></tr>'
        '<tr><td>Design &amp; 3D preview</td><td class="y">Included, approved before work starts</td><td>Rough sketch or extra charge</td></tr>'
        '<tr><td>Quotation</td><td class="y">Itemised BOQ, no hidden costs</td><td>Lump-sum, variations later</td></tr>'
        '<tr><td>Materials</td><td class="y">Brand + bill + ISI mark shown</td><td>Often unbranded, no bills</td></tr>'
        '<tr><td>Timeline</td><td class="y">Fixed: site visit within %s</td><td>Open-ended, delays common</td></tr>'
        '<tr><td>After-service</td><td class="y">Written warranty &amp; support</td><td>Verbal promise</td></tr>'
        '</table></div></section>' % (s, esc(turnaround)))


def checklist():
    return (
        '<section class="card"><h2>\u2705 3-Point Plywood &amp; Material Verification Checklist</h2>'
        '<ul class="ck">'
        '<li><b>Check the ISI mark &amp; bill:</b> BWP/marine ply should carry the IS 710 mark, MR-grade IS 303. Ask for the brand invoice and batch number.</li>'
        '<li><b>Measure real thickness &amp; core:</b> Kitchen carcass should be 18 mm; look at the edge for gaps, patches or soft core.</li>'
        '<li><b>Verify hardware &amp; finish:</b> Named-brand hinges and channels, proper edge-banding, laminate/finish code written in the BOQ.</li>'
        '</ul></section>')


def faq_html(faqs):
    out = ['<section class="card"><h2>Frequently Asked Questions</h2>']
    for qn, an in faqs:
        out.append('<details><summary>%s</summary><p>%s</p></details>' % (esc(qn), esc(an)))
    out.append('</section>')
    return "".join(out)


def footer_html():
    links = " &bull; ".join('<a href="https://%s.netlify.app/" rel="noopener">%s</a>' % (s, esc(n)) for s, n in SISTERS)
    return (
        '<footer class="ft"><div class="wrap">'
        '<p><b>%s</b> \u2013 independent local directory of verified interior &amp; renovation rates in Bhubaneswar &amp; Khordha, Odisha. '
        'Prices are indicative ranges and the final quote follows a free site visit.</p>'
        '<p><b>Our Bhubaneswar network:</b> %s</p>'
        '<p><a href="/">Home</a> &bull; &copy; %d %s</p>'
        '</div></footer>' % (esc(SITE_NAME), links, TODAY.year, esc(SHORT_NAME)))


def graph_wrap(nodes):
    return {"@context": "https://schema.org", "@graph": nodes}


def breadcrumb_node(url, crumbs):
    return {"@type": "BreadcrumbList", "@id": url + "#breadcrumb",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": u}
                                for i, (n, u) in enumerate(crumbs)]}


def place_node(locality, pin):
    return {"@type": "Place", "name": "%s, Bhubaneswar" % locality,
            "address": {"@type": "PostalAddress", "addressLocality": locality, "addressRegion": "Odisha",
                        "postalCode": pin, "addressCountry": "IN"},
            "geo": {"@type": "GeoCoordinates", "latitude": BBSR_LAT, "longitude": BBSR_LON}}


def webpage_node(url, name, desc):
    return {"@type": "WebPage", "@id": url + "#webpage", "url": url, "name": name, "description": desc,
            "inLanguage": "en-IN", "dateModified": TODAY_ISO,
            "isPartOf": {"@type": "WebSite", "@id": DOMAIN + "/#website", "name": SITE_NAME, "url": DOMAIN + "/"}}


def business_node(url, name, locality, pin, phone, price):
    return {"@type": "HomeAndConstructionBusiness", "@id": url + "#business", "name": name, "url": url,
            "description": NICHE + " in Bhubaneswar, Odisha",
            "telephone": "+" + norm_wa(phone), "priceRange": price,
            "address": {"@type": "PostalAddress", "addressLocality": locality, "addressRegion": "Odisha",
                        "postalCode": pin, "addressCountry": "IN"},
            "geo": {"@type": "GeoCoordinates", "latitude": BBSR_LAT, "longitude": BBSR_LON},
            "areaServed": [{"@type": "City", "name": "Bhubaneswar"}, place_node(locality, pin)]}


def service_node(url, service, locality, pin, price):
    return {"@type": "Service", "@id": url + "#service", "serviceType": service, "name": service + " in " + locality,
            "provider": {"@id": url + "#business"},
            "areaServed": [{"@type": "City", "name": "Bhubaneswar"}, place_node(locality, pin)],
            "offers": {"@type": "Offer", "priceCurrency": "INR", "description": price}}


def faq_node(url, faqs):
    return {"@type": "FAQPage", "@id": url + "#faq", "dateModified": TODAY_ISO,
            "mainEntity": [{"@type": "Question", "name": qn,
                            "acceptedAnswer": {"@type": "Answer", "text": an}} for qn, an in faqs]}


def shell(title, desc, canon, graph, slug, locality, service, pincode, landmark, wa, phone, inner, sponsor_loc):
    wa_n = norm_wa(wa)
    ph_n = norm_wa(phone) or wa_n
    default_msg = ("Hi, I need %s in %s, Bhubaneswar (%s). Please share verified rates and a free site visit slot."
                   % (service, locality, pincode))
    head = (
        '<!DOCTYPE html>\n<html lang="en-IN">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        '<title>%s</title>\n<meta name="description" content="%s">\n'
        '<meta name="robots" content="index, follow, max-snippet:-1, max-image-preview:large">\n'
        '<link rel="canonical" href="%s">\n'
        '<meta property="og:type" content="website">\n<meta property="og:locale" content="en_IN">\n'
        '<meta property="og:site_name" content="%s">\n<meta property="og:title" content="%s">\n'
        '<meta property="og:description" content="%s">\n<meta property="og:url" content="%s">\n'
        '<meta property="og:updated_time" content="%s">\n<meta property="article:modified_time" content="%s">\n'
        '<meta name="twitter:card" content="summary">\n<meta name="theme-color" content="#16a34a">\n'
        '<meta name="generator" content="empire-build-%s">\n'
        '<script type="application/ld+json">%s</script>\n<style>%s</style>\n</head>\n'
        % (esc(title), esc(desc), esc(canon), esc(SITE_NAME), esc(title), esc(desc), esc(canon),
           TODAY_ISO, TODAY_ISO, BUILD_ID, jdump(graph), CSS))
    body_open = (
        '<body data-slug="%s" data-locality="%s" data-service="%s" data-pincode="%s" data-landmark="%s" '
        'data-default-wa="%s" data-default-phone="%s">\n'
        % (esc(slug), esc(locality), esc(service), esc(pincode), esc(landmark), esc(wa_n), esc(ph_n)))
    header = ('<header class="hd"><a href="/">\U0001f3e0 %s</a>'
              '<span>Rates Verified for <b class="js-month">%s</b></span></header>\n' % (esc(SHORT_NAME), MONTH_YEAR))
    bar = ('<div class="bar"><a class="btn call js-call" href="tel:+%s">\U0001f4de Call Now</a>'
           '<a class="btn js-wa" data-msg="%s" href="%s" target="_blank" rel="noopener">\U0001f4ac WhatsApp</a></div>\n'
           % (esc(ph_n), esc(default_msg), esc(wa_link(wa_n, default_msg))))
    return (head + body_open + header + '<div class="wrap">' + sponsor_slot(sponsor_loc, slug) + '</div>\n'
            + '<main class="wrap">' + inner + '</main>\n' + footer_html() + bar
            + '<script>' + JS + '</script>\n</body>\n</html>\n')


def link_grid(items):
    return '<ul class="grid">' + "".join(
        '<li><a href="%s">%s<small>%s</small></a></li>' % (esc(u), esc(t), esc(s)) for u, t, s in items) + '</ul>'


# --------------------------------------------------------------------------
# PAGE BUILDERS
# --------------------------------------------------------------------------


def build_landing(r, rel_rows, near_rows, loc_name):
    slug, service, locality, city, pin = r["slug"], r["service"], r["locality"], r["city"], r["pincode"]
    landmark, price, turn = r["landmark"], r["price_range"], r["turnaround"]
    url = r["url"]
    hub_url = "%s/area/%s/" % (DOMAIN, r["loc_slug"])
    title = "%s in %s, %s (%s) \u2013 %s | Verified Rates" % (service, locality, city, pin, price)
    desc = ("%s in %s, %s %s: verified rate %s. Free site visit within %s near %s. Updated rates, FAQs & instant WhatsApp estimate."
            % (service, locality, city, pin, price, turn, landmark))
    faqs = [(r["faq_q"] or "What is the cost of %s in %s?" % (service, locality),
             r["faq_a"] or "Typical cost is %s depending on size and finish." % price),
            ("What is the cost of %s in %s, Bhubaneswar?" % (service, locality),
             "Verified local rates are %s as of %s. A free site visit gives you an exact itemised quote." % (price, MONTH_YEAR)),
            ("How soon can I get a site visit in %s?" % locality,
             "Free site visits in %s (%s) are scheduled within %s." % (locality, pin, turn))]
    graph = graph_wrap([
        webpage_node(url, title, desc),
        breadcrumb_node(url, [("Home", DOMAIN + "/"), (locality + " Interiors", hub_url), (service, url)]),
        business_node(url, "%s \u2013 %s" % (SHORT_NAME, locality), locality, pin, r["phone"], price),
        service_node(url, service, locality, pin, price),
        faq_node(url, faqs)])
    low, high, unit = parse_price(price)
    showroom = high * 1.35
    showroom = round(showroom) if unit else int(-(-showroom // 1000) * 1000)
    sfx = " /sq.ft" if unit else ""
    answer = ("%s in %s, %s (%s) costs <b>%s</b> as of <span class='js-month'>%s</span>. Verified teams cover %s and nearby lanes, "
              "offer a free site visit within %s, and hold a %s local rating from Bhubaneswar homeowners."
              % (esc(service), esc(locality), esc(city), esc(pin), esc(price), MONTH_YEAR, esc(landmark), esc(turn), esc(LOCAL_RATING)))
    unit_note = "Rate is per sq.ft - estimate multiplies by typical area." if unit else "Estimate scales with property size and finish."
    sizes = [("1 BHK", 0.7, 600), ("2 BHK", 1.0, 900), ("3 BHK", 1.35, 1250), ("4 BHK / Villa", 1.8, 1800)]
    tiers = [("Basic", 0.1), ("Premium", 0.5), ("Luxury", 0.9)]
    starts = [("Within 7 days", 0.06), ("Within 1 month", 0.04), ("In 1-3 months", 0.02), ("Just exploring", 0.0)]

    def chips(group, opts, with_a=False):
        o = ['<div class="chips" data-group="%s">' % group]
        for item in opts:
            a = ' data-a="%s"' % item[2] if with_a else ""
            o.append('<button type="button" class="chip" data-v="%s" data-f="%s"%s>%s</button>'
                     % (esc(item[0]), item[1], a, esc(item[0])))
        o.append('</div>')
        return "".join(o)

    estimator = (
        '<section class="card" id="estimator" data-low="%d" data-high="%d" data-unit="%d">'
        '<h2>\U0001f525 Red-Hot Interior Estimate Builder (2 Steps, 20 Seconds)</h2>'
        '<div class="steps"><span id="stp1" class="on"></span><span id="stp2"></span></div>'
        '<div id="est-s1"><p class="lbl">Step 1 of 2 \u2013 Property Size</p>%s'
        '<p class="lbl">Finish Tier</p>%s'
        '<button type="button" id="est-next" class="btn block" disabled>Next \u2192 Choose Start Timeline</button></div>'
        '<div id="est-s2" hidden><p class="lbl">Step 2 of 2 \u2013 When do you want to start?</p>%s'
        '<div id="est-res" hidden><div class="est-range-wrap"><p class="lbl">Your Estimated Project Cost</p>'
        '<div class="est-range" id="est-range">-</div>'
        '<p>Typical showroom quote: <s id="est-show">-</s> &nbsp;<span class="save">SAVE UP TO 25%%</span></p>'
        '<p style="font-size:13px;color:#475569">%s Final price after free site visit.</p></div>'
        '<a id="est-wa" class="btn block js-wa" data-msg="" href="#" target="_blank" rel="noopener">\U0001f4ac Send Pre-Qualified Request on WhatsApp</a></div>'
        '<p><button type="button" id="est-back" class="chip">\u2190 Change details</button></p></div></section>'
        % (low, high, 1 if unit else 0, chips("size", sizes, True), chips("tier", tiers), chips("start", starts), esc(unit_note)))

    anchor = ('<section class="card"><div class="anchor"><span>Showroom price:</span><s>%s%s</s>'
              '<span class="now">%s</span><span class="save">LOCAL VERIFIED RATE</span></div>'
              '<p style="margin:6px 0 0;color:#475569">Direct local rate for %s near %s \u2013 no showroom markup.</p>'
              '<a class="btn block js-wa" style="margin-top:10px" data-msg="Hi, I want the verified rate and a free site visit for %s in %s (%s)." href="#">\U0001f4ac Get Exact Quote on WhatsApp</a></section>'
              % (esc(inr(showroom)), sfx, esc(price), esc(locality), esc(landmark), esc(service), esc(locality), esc(pin)))

    related = "".join('<li><a href="/%s/">%s in %s</a></li>' % (esc(x["slug"]), esc(x["service"]), esc(x["locality"])) for x in rel_rows)
    nearby = "".join('<li><a href="/%s/">%s in %s</a></li>' % (esc(x["slug"]), esc(x["service"]), esc(x["locality"])) for x in near_rows)
    mesh = ('<section class="card"><h2>More Services in %s</h2><ul>%s</ul>'
            '<h2 style="margin-top:12px">%s in Nearby Bhubaneswar Localities</h2><ul>%s</ul>'
            '<p><a href="/area/%s/">All interior services in %s \u2192</a></p></section>'
            % (esc(locality), related, esc(service), nearby, esc(r["loc_slug"]), esc(locality)))

    inner = (
        '<nav class="crumbs" aria-label="Breadcrumb"><a href="/">Home</a> \u203a <a href="/area/%s/">%s</a> \u203a <span>%s</span></nav>'
        '<h1>%s in %s, %s \u2013 Verified %s Rates</h1>'
        '<div class="answer"><p>%s</p></div>%s%s%s%s%s%s%s%s%s'
        % (esc(r["loc_slug"]), esc(locality), esc(service), esc(service), esc(locality), esc(city), MONTH_YEAR,
           answer, fresh_badges(), urgency_strip(slug, locality), anchor, estimator, vip_box(locality, url),
           comparison_table(service, turn), checklist(), faq_html(faqs), mesh))
    write("%s/index.html" % slug,
          shell(title, desc, url, graph, slug, locality, service, pin, landmark, r["whatsapp"], r["phone"], inner, locality))


def build_area_hub(ls, rows, pins_by_loc):
    locality = rows[0]["locality"]
    url = "%s/area/%s/" % (DOMAIN, ls)
    pins = sorted({x["pincode"] for x in rows if x["pincode"]})
    pin_main = pins[0] if pins else ""
    services = sorted({x["service"] for x in rows})
    title = "Interiors & Renovation in %s, Bhubaneswar \u2013 %d Services, Verified Rates" % (locality, len(services))
    desc = ("Compare verified rates for %d interior & renovation services in %s, Bhubaneswar (%s). "
            "Modular kitchen, false ceiling, painting & more with free site visits." % (len(services), locality, ", ".join(pins) or "Odisha"))
    faqs = [("Which interior services are available in %s?" % locality,
             "%d services including %s are available in %s, Bhubaneswar." % (len(services), ", ".join(services[:4]), locality)),
            ("Are site visits free in %s?" % locality,
             "Yes. Free site visits are scheduled in %s, usually within %s." % (locality, rows[0]["turnaround"])),
            (rows[0]["faq_q"] or "How do I get an exact quote?", rows[0]["faq_a"] or "Use the estimate builder or WhatsApp us for a free site visit.")]
    graph = graph_wrap([
        webpage_node(url, title, desc),
        breadcrumb_node(url, [("Home", DOMAIN + "/"), (locality + " Interiors", url)]),
        business_node(url, "%s \u2013 %s" % (SHORT_NAME, locality), locality, pin_main, rows[0]["phone"], rows[0]["price_range"]),
        service_node(url, "Interior & Renovation Services", locality, pin_main, rows[0]["price_range"]),
        faq_node(url, faqs)])
    answer = ("%s, Bhubaneswar (%s) has %d verified interior &amp; renovation services, with rates starting from %s as of "
              "<span class='js-month'>%s</span>. Free site visits cover %s and nearby lanes within %s; local rating %s."
              % (esc(locality), esc(", ".join(pins)), len(services), esc(rows[0]["price_range"]), MONTH_YEAR,
                 esc(rows[0]["landmark"]), esc(rows[0]["turnaround"]), esc(LOCAL_RATING)))
    svc_items = [("/%s/" % x["slug"], x["service"], x["price_range"]) for x in sorted(rows, key=lambda z: (z["service"], z["slug"]))]
    pin_items = [("/pincode/%s/" % digits(p), "Pincode %s" % p, "Bhubaneswar") for p in pins if digits(p)]
    inner = (
        '<nav class="crumbs"><a href="/">Home</a> \u203a <span>%s</span></nav>'
        '<h1>Interiors &amp; Renovation in %s, Bhubaneswar</h1><div class="answer"><p>%s</p></div>%s%s'
        '<section class="card"><h2>All Services in %s</h2>%s</section>'
        '%s<section class="card"><h2>Pincodes Covered</h2>%s</section>%s'
        % (esc(locality), esc(locality), answer, fresh_badges(), urgency_strip("area-" + ls, locality),
           esc(locality), link_grid(svc_items), vip_box(locality, url), link_grid(pin_items), faq_html(faqs)))
    write("area/%s/index.html" % ls,
          shell(title, desc, url, graph, "area-" + ls, locality, "All Interior Services", pin_main, rows[0]["landmark"],
                rows[0]["whatsapp"], rows[0]["phone"], inner, locality))


def build_pin_hub(pslug, rows, loc_names):
    pin = rows[0]["pincode"]
    url = "%s/pincode/%s/" % (DOMAIN, pslug)
    locs = sorted({x["loc_slug"] for x in rows})
    locality = loc_names[locs[0]]
    title = "Interior & Renovation Rates in Bhubaneswar %s \u2013 %d Localities | Verified" % (pin, len(locs))
    desc = ("Verified interior, modular kitchen, false ceiling & painting rates for Bhubaneswar pincode %s across %d localities. Free site visits." % (pin, len(locs)))
    faqs = [("Which areas does pincode %s cover?" % pin,
             "Pincode %s coverage on this site includes %s." % (pin, ", ".join(loc_names[l] for l in locs[:5]))),
            ("Is a site visit free in %s?" % pin, "Yes, free site visits are arranged within %s." % rows[0]["turnaround"]),
            (rows[0]["faq_q"] or "How do I get an exact quote?", rows[0]["faq_a"] or "Use the estimate builder or WhatsApp us.")]
    graph = graph_wrap([
        webpage_node(url, title, desc),
        breadcrumb_node(url, [("Home", DOMAIN + "/"), ("Pincode " + pin, url)]),
        business_node(url, "%s \u2013 %s" % (SHORT_NAME, pin), locality, pin, rows[0]["phone"], rows[0]["price_range"]),
        service_node(url, "Interior & Renovation Services", locality, pin, rows[0]["price_range"]),
        faq_node(url, faqs)])
    answer = ("Bhubaneswar pincode %s covers %d localities with verified interior &amp; renovation rates from %s as of "
              "<span class='js-month'>%s</span>. Free site visits near %s within %s; local rating %s."
              % (esc(pin), len(locs), esc(rows[0]["price_range"]), MONTH_YEAR, esc(rows[0]["landmark"]), esc(rows[0]["turnaround"]), esc(LOCAL_RATING)))
    loc_items = [("/area/%s/" % l, loc_names[l], "Area hub") for l in locs]
    svc_items = [("/%s/" % x["slug"], "%s \u2013 %s" % (x["service"], x["locality"]), x["price_range"])
                 for x in sorted(rows, key=lambda z: (z["locality"], z["service"], z["slug"]))]
    inner = (
        '<nav class="crumbs"><a href="/">Home</a> \u203a <span>Pincode %s</span></nav>'
        '<h1>Interior &amp; Renovation Rates \u2013 Bhubaneswar %s</h1><div class="answer"><p>%s</p></div>%s%s'
        '<section class="card"><h2>Localities in %s</h2>%s</section>'
        '%s<section class="card"><h2>All Verified Services in %s</h2>%s</section>%s'
        % (esc(pin), esc(pin), answer, fresh_badges(), urgency_strip("pin-" + pslug, locality), esc(pin),
           link_grid(loc_items), vip_box("Bhubaneswar " + pin, url), esc(pin), link_grid(svc_items), faq_html(faqs)))
    write("pincode/%s/index.html" % pslug,
          shell(title, desc, url, graph, "pin-" + pslug, locality, "All Interior Services", pin, rows[0]["landmark"],
                rows[0]["whatsapp"], rows[0]["phone"], inner, "Bhubaneswar " + pin))


def build_home(rows, by_loc, by_pin, loc_names):
    url = DOMAIN + "/"
    r0 = rows[0]
    services = sorted({x["service"] for x in rows})
    title = "%s" % SITE_NAME
    desc = ("Verified rates for modular kitchen, false ceiling, painting & home renovation across %d Bhubaneswar localities and %d pincodes. Free site visits, updated daily."
            % (len(by_loc), len(by_pin)))
    faqs = [("How much does home interior work cost in Bhubaneswar?",
             "Rates vary by service, size and finish. Every locality page lists a verified price range, updated for %s." % MONTH_YEAR),
            ("Do you offer free site visits in Bhubaneswar?", "Yes, free site visits are arranged across Bhubaneswar and Khordha."),
            ("Which services are covered?", "%s." % ", ".join(services[:6]))]
    site_node = {"@type": "WebSite", "@id": DOMAIN + "/#website", "name": SITE_NAME, "url": url, "inLanguage": "en-IN"}
    biz = {"@type": "HomeAndConstructionBusiness", "@id": url + "#business", "name": SHORT_NAME, "url": url,
           "description": NICHE + " in Bhubaneswar & Khordha, Odisha", "telephone": "+" + norm_wa(r0["phone"]),
           "address": {"@type": "PostalAddress", "addressLocality": "Bhubaneswar", "addressRegion": "Odisha", "addressCountry": "IN"},
           "geo": {"@type": "GeoCoordinates", "latitude": BBSR_LAT, "longitude": BBSR_LON},
           "areaServed": [{"@type": "City", "name": "Bhubaneswar"}, {"@type": "AdministrativeArea", "name": "Khordha, Odisha"}]}
    graph = graph_wrap([site_node, webpage_node(url, title, desc), breadcrumb_node(url, [("Home", url)]), biz, faq_node(url, faqs)])
    answer = ("Compare verified %s rates across %d Bhubaneswar localities and %d pincodes, last verified <span class='js-month'>%s</span>. "
              "Pick your area, get an instant estimate and book a free site visit; local rating %s."
              % (esc(", ".join(services[:3]).lower()), len(by_loc), len(by_pin), MONTH_YEAR, esc(LOCAL_RATING)))
    loc_items = [("/area/%s/" % l, loc_names[l], "%d services" % len(by_loc[l])) for l in sorted(by_loc, key=lambda z: loc_names[z])]
    pin_items = [("/pincode/%s/" % p, "Pincode %s" % by_pin[p][0]["pincode"], "%d pages" % len(by_pin[p])) for p in sorted(by_pin)]
    inner = (
        '<h1>%s</h1><div class="answer"><p>%s</p></div>%s%s'
        '<section class="card"><h2>Services We Cover</h2><p>%s.</p></section>'
        '<section class="card"><h2>Browse %d Bhubaneswar Localities</h2>%s</section>'
        '<section class="card"><h2>Browse %d Pincodes</h2>%s</section>%s%s'
        % (esc(SITE_NAME), answer, fresh_badges(), urgency_strip("home", "Bhubaneswar"), esc(", ".join(services)),
           len(by_loc), link_grid(loc_items), len(by_pin), link_grid(pin_items), vip_box("Bhubaneswar", url), faq_html(faqs)))
    write("index.html", shell(title, desc, url, graph, "home", "Bhubaneswar", "Interiors & Renovation", "",
                              "Bhubaneswar", r0["whatsapp"], r0["phone"], inner, "Bhubaneswar"))


# --------------------------------------------------------------------------
# SITEMAPS / ROBOTS / HEADERS / INDEXNOW
# --------------------------------------------------------------------------


def build_sitemaps(urls):
    chunks = [urls[i:i + SITEMAP_CHUNK] for i in range(0, len(urls), SITEMAP_CHUNK)]
    index = ['<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for n, chunk in enumerate(chunks, 1):
        body = ['<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
        for u in chunk:
            body.append("<url><loc>%s</loc><lastmod>%s</lastmod><changefreq>daily</changefreq></url>" % (esc(u), TODAY_ISO))
        body.append("</urlset>\n")
        write("sitemap-%d.xml" % n, "\n".join(body))
        index.append("<sitemap><loc>%s/sitemap-%d.xml</loc><lastmod>%s</lastmod></sitemap>" % (DOMAIN, n, TODAY_ISO))
    index.append("</sitemapindex>\n")
    write("sitemap-index.xml", "\n".join(index))
    return len(chunks)


def build_static_files():
    write("robots.txt", "User-agent: *\nAllow: /\n\nSitemap: %s/sitemap-index.xml\n" % DOMAIN)
    write("_headers",
          "/*\n  X-Robots-Tag: index, follow\n  X-Content-Type-Options: nosniff\n"
          "  Referrer-Policy: strict-origin-when-cross-origin\n  Cache-Control: public, max-age=0, must-revalidate\n\n"
          "/*.xml\n  Content-Type: application/xml; charset=utf-8\n\n"
          "/%s.txt\n  Content-Type: text/plain; charset=utf-8\n" % INDEXNOW_KEY)
    write("%s.txt" % INDEXNOW_KEY, INDEXNOW_KEY)


def ping_indexnow(urls):
    if os.environ.get("SKIP_INDEXNOW"):
        print("IndexNow: skipped (SKIP_INDEXNOW set)")
        return
    host = DOMAIN.replace("https://", "").replace("http://", "").rstrip("/")
    for i in range(0, len(urls), INDEXNOW_BATCH):
        payload = {"host": host, "key": INDEXNOW_KEY,
                   "keyLocation": "%s/%s.txt" % (DOMAIN, INDEXNOW_KEY),
                   "urlList": urls[i:i + INDEXNOW_BATCH]}
        try:
            req = urllib.request.Request(INDEXNOW_ENDPOINT, data=json.dumps(payload).encode("utf-8"),
                                         headers={"Content-Type": "application/json; charset=utf-8"}, method="POST")
            with urllib.request.urlopen(req, timeout=15) as resp:
                print("IndexNow batch %d -> HTTP %s" % (i // INDEXNOW_BATCH + 1, resp.status))
        except Exception as exc:  # never fail the build because of a ping
            print("IndexNow batch %d failed (ignored): %s" % (i // INDEXNOW_BATCH + 1, exc))


# --------------------------------------------------------------------------
# MAIN
# --------------------------------------------------------------------------
BUILD_ID = "0"
if os.path.exists(CSV_PATH):
    with open(CSV_PATH, "rb") as _fh:
        BUILD_ID = hashlib.md5(_fh.read()).hexdigest()[:10]


def main():
    rows = load_rows()
    rm_tree(OUT_DIR)
    os.makedirs(OUT_DIR, exist_ok=True)

    by_loc, by_pin, loc_names = {}, {}, {}
    loc_services, svc_locs, first_row = {}, {}, {}
    for r in rows:
        by_loc.setdefault(r["loc_slug"], []).append(r)
        loc_names.setdefault(r["loc_slug"], r["locality"])
        if r["pin_slug"]:
            by_pin.setdefault(r["pin_slug"], []).append(r)
        first_row.setdefault((r["loc_slug"], r["service"]), r)
    for (ls, sv) in first_row:
        loc_services.setdefault(ls, set()).add(sv)
        svc_locs.setdefault(sv, set()).add(ls)
    loc_services = {k: sorted(v) for k, v in loc_services.items()}
    svc_locs = {k: sorted(v) for k, v in svc_locs.items()}

    for n, r in enumerate(rows, 1):
        rng = random.Random(r["slug"])
        others = [s for s in loc_services[r["loc_slug"]] if s != r["service"]]
        rel = [first_row[(r["loc_slug"], s)] for s in rng.sample(others, min(3, len(others)))]
        locs = [l for l in svc_locs[r["service"]] if l != r["loc_slug"]]
        near = [first_row[(l, r["service"])] for l in rng.sample(locs, min(3, len(locs)))]
        build_landing(r, rel, near, loc_names)
        if n % 2000 == 0:
            print("  landing pages: %d / %d" % (n, len(rows)))

    for ls in sorted(by_loc):
        build_area_hub(ls, by_loc[ls], None)
    for p in sorted(by_pin):
        build_pin_hub(p, by_pin[p], loc_names)
    build_home(rows, by_loc, by_pin, loc_names)

    urls = [DOMAIN + "/"]
    urls += ["%s/area/%s/" % (DOMAIN, l) for l in sorted(by_loc)]
    urls += ["%s/pincode/%s/" % (DOMAIN, p) for p in sorted(by_pin)]
    urls += [r["url"] for r in rows]
    n_maps = build_sitemaps(urls)
    build_static_files()
    print("Built %d landing pages, %d area hubs, %d pincode hubs, 1 homepage, %d sitemaps (%s)."
          % (len(rows), len(by_loc), len(by_pin), n_maps, TODAY_ISO))
    ping_indexnow(urls)
    print("Done. Deploy the '%s' folder to Netlify." % OUT_DIR)


if __name__ == "__main__":
    main()
