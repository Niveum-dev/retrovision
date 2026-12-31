// The app on the front page: the TV app's screen on a computer, the phone app's on a phone. Every channel follows the visitor's clock, so what's on is really "already on":
// flip away and back and it has moved along. No sound, nothing sent anywhere.
(function () {
  var CH = [
    ["02", "Cartoons", [["Robo Pals", "Wheels", 30], ["Captain Comet", "Comet vs. Comet", 30]], "150,170,190"],
    ["03", "Comedy", [["Third Floor", "The Cake", 30], ["Night Shift Diner", "Table Six", 30]], "200,130,170"],
    ["04", "Movies", [["The Long Voyage", "", 105], ["Midnight Arcade", "", 90]], "110,180,190"],
    ["05", "Drama", [["Harbor Lights", "Low Tide", 60], ["County General West", "Rounds", 60]], "110,110,165"],
    ["06", "Kids", [["Puddle Street", "Hold On Tight", 30], ["Milo & the Moon", "The Lost Kite", 30]], "120,185,215"],
    ["07", "Mystery", [["Fog Lane", "Footsteps", 60], ["Inspector Vale", "The Third Key", 60]], "205,130,60"],
    ["08", "Variety", [["Saturday Dance", "Moonlight", 60], ["The Late Hour", "", 60]], "190,110,200"],
    ["09", "Adventure", [["The Far Signal", "Night Shift", 60], ["Station Nine", "Signal", 60]], "80,110,190"]];
  var OFF = [11, 19, 38, 25, 7, 33, 14, 41], MIN = 60000, $ = function (i) { return document.getElementById(i); };
  var tv = $("tv"), v = $("vid"), cur = 0, look = "crt", on = true, flips = 0, looks = 0, gen = 0, bt, st, rz;
  var calm = matchMedia("(prefers-reduced-motion: reduce)").matches, frugal = calm || (navigator.connection && navigator.connection.saveData);
  document.documentElement.className = "js";
  function esc(s) { return s.replace(/&/g, "&amp;"); }
  // What channel i has on at time t: its shows, round and round.
  function at(i, t) {
    var s = CH[i][2], all = 0, k; for (k = 0; k < s.length; k++) all += s[k][2];
    var m = (t / MIN + OFF[i]) % all, a = 0;
    for (k = 0; k < s.length; k++) { if (m < a + s[k][2]) break; a += s[k][2]; }
    return { s: s[k], in: Math.floor(m - a), start: t - (m - a) * MIN, end: t + (a + s[k][2] - m) * MIN, pct: (m - a) / s[k][2] * 100, next: s[(k + 1) % s.length] };
  }
  function clock(t) { return new Date(t).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }); }
  function name(s) { return esc(s[0] + (s[1] ? " · " + s[1] : "")); }
  function row(i) { var a = at(i, Date.now()); return '<span class="n">' + CH[i][0] + '</span><span><b>' + CH[i][1] + "</b><span>" + name(a.s) + "</span>" + '<i><u style="width:' + a.pct + '%"></u></i></span>'; }
  // Snow: the app's own static, drawn small and stretched; it lies over the picture only while a channel comes in.
  var c = $("snow"), x = c.getContext("2d"), im = x.createImageData(160, 90), last = 0;
  // VHS: the app's tape grain, as its own Filter picture in Settings shows it: 34 of 255 strong and without the scan lines
  // (over the real picture the app has lines too and 18; here the tape effect has to be seen: Joshua, 2026-12-31).
  var gx = $("vhs").getContext("2d"), gm = gx.createImageData(320, 180), glast = 0;
  function noise(t) {
    var d, i;
    if (tv.classList.contains("tuning") && t - last > 40) { last = t; for (d = im.data, i = 0; i < d.length; i += 4) { d[i] = d[i + 1] = d[i + 2] = 40 + Math.random() * 150; d[i + 3] = 255; } x.putImageData(im, 0, 0); }
    if (look === "vhs" && t - glast > 50) { glast = t; for (d = gm.data, i = 0; i < d.length; i += 4) { d[i] = d[i + 1] = d[i + 2] = Math.random() * 255 | 0; d[i + 3] = 34; } gx.putImageData(gm, 0, 0); }
    if (!calm) requestAnimationFrame(noise);
  }
  noise(100);
  function say(s) { $("say").innerHTML = s; }
  function banner(ms) {
    var n = Date.now(), a = at(cur, n);
    $("ban").innerHTML = "<b>CH " + CH[cur][0] + "</b>" + CH[cur][1].toUpperCase() + "<i>" + name(a.s) + "</i><em>" + Math.max(1, Math.round((a.end - n) / MIN)) + " min left</em>"; $("tm").textContent = clock(n);
    tv.classList.add("showb"); clearTimeout(bt); bt = setTimeout(function () { tv.classList.remove("showb"); }, ms || 5000);
  }
  // The app's own source button: where the channels come from.
  var SRC = [["Plex", "Your shows and movies", "Your Plex library, as channels."], ["Jellyfin", "Your shows and movies", "Your Jellyfin library, as channels. Same guide, same flipping."],
    ["Playlist link", "Any .m3u channel list", "The channels in your own list, with their guide."], ["Channel server", "Tunarr, ErsatzTV", "The channels you already built in Tunarr or ErsatzTV."]], src = 0, picking = false;
  function sources(y) {
    picking = y; $("src").setAttribute("aria-expanded", y); $("src").textContent = "▾ " + (y ? "WHERE FROM?" : SRC[src][0].toUpperCase());
    if (!y) { $("list").innerHTML = CH.map(function (_, i) { return '<button class="row" data-i="' + i + '"></button>'; }).join(""); return paint(); }
    $("list").innerHTML = SRC.map(function (s, i) { return '<button class="row' + (i === src ? " on" : "") + '" data-s="' + i + '"><span class="n">' + (i === src ? "✓" : "") + "</span><span><b>" + s[0] + "</b><span>" + s[1] + "</span></span></button>"; }).join("");
  }
  $("src").onclick = function () { sources(!picking); if (picking) say("In the app, this is where you choose what to watch from."); };
  function mark() {
    if (picking) return;
    [].forEach.call(document.querySelectorAll("#list .row,#grid .gr[data-i]"), function (e) { var y = +e.dataset.i === cur; e.classList.toggle("on", y); e.setAttribute("aria-pressed", y); });
    var l = $("list"), r = l.children[cur]; if (l.scrollHeight > l.clientHeight) l.scrollTop = r.offsetTop - l.offsetTop - 60;
    tv.style.setProperty("--tint", CH[cur][3]);
  }
  function play(first) {
    var g = ++gen, f = "tv/" + CH[cur][0], t0 = Date.now(), done = false;
    function show() { if (g !== gen || done) return; done = true; setTimeout(function () { if (g === gen) tv.classList.remove("tuning"); }, first ? 0 : Math.max(0, 420 - (Date.now() - t0))); }
    if (!first) tv.classList.add("tuning");
    v.poster = f + ".jpg"; v.removeAttribute("src"); v.load();
    if (frugal) return show();
    v.src = f + ".mp4";
    v.onloadedmetadata = function () { if (g === gen && v.duration) v.currentTime = Date.now() / 1000 % v.duration; };  // joined in progress
    v.onplaying = show; v.onerror = show; setTimeout(show, 2500);
    var p = v.play(); if (p) p.catch(show);
  }
  function tune(i, how) {
    if (!on) power();
    if (i === cur && how) return banner();
    cur = (i + CH.length) % CH.length; flips++;
    play(); banner(); mark(); if (look === "vhs") sp();
    var a = at(cur, Date.now()), t = "<b>" + esc(a.s[0]) + "</b>";
    say(flips === 1 ? (a.in < 1 ? "You caught " + t + " just as it began." : "You came in " + a.in + (a.in === 1 ? " minute" : " minutes") + " into " + t + ". Nobody pressed play. That's the whole idea.")
      : flips === 2 ? "Every channel keeps going without you. Come back later and it will have moved on."
      : flips === 3 && !looks ? "Now try the filter: Off, CRT or VHS."
      : t + " is on until " + clock(a.end) + ". Then: " + esc(a.next[0]) + ".");
  }
  function sp() { tv.classList.add("sping"); clearTimeout(st); st = setTimeout(function () { tv.classList.remove("sping"); }, 3500); }
  function setLook(l, byHand) {
    look = l; ["crt", "vhs"].forEach(function (k) { tv.classList.toggle(k, k === l); });
    [].forEach.call(document.querySelectorAll(".seg button"), function (b) { b.setAttribute("aria-pressed", b.dataset.l === l); });
    tv.classList.remove("sping"); if (l === "vhs") sp();
    if (byHand) { looks++; if (innerWidth > 640) list(0); if (calm) noise(1e9); say({ off: "<b>Off.</b> Just the picture, clean.", crt: "<b>CRT.</b> Scan lines and a soft glow over the picture.", vhs: "<b>VHS.</b> Soft tape grain, and PLAY ▶ SP in the corner. Comes with Plus." }[l]); }
  }
  function power() {
    on = !on; tv.classList.toggle("isoff", !on); $("pw").setAttribute("aria-label", on ? "Turn it off" : "Turn it on");
    if (on) { play(); banner(); say("Back on, and the show has moved along."); } else { v.pause(); tv.classList.remove("showb", "sping"); say("Off, with a glowing dot. Tap the picture to turn it back on."); }
  }
  // The lists, the posters and the guide, all from the same schedule.
  $("list").className = "list first";
  $("list").innerHTML = CH.map(function (_, i) { return '<button class="row" data-i="' + i + '"></button>'; }).join("");
  function paint() {
    var now = Date.now(), from = now - now % (30 * MIN), span = innerWidth < 700 ? 60 : 120, i;
    $("clk").textContent = clock(now);
    if (!picking) [].forEach.call($("list").children, function (e, k) { e.innerHTML = row(k); });
    var h = '<div class="gr gh"><div class="c"></div><div class="lane">'; for (i = 0; i < span; i += 30) h += '<span style="left:' + i / span * 100 + '%">' + clock(from + i * MIN) + "</span>"; h += "</div></div>";
    CH.forEach(function (ch, k) {
      h += '<button class="gr" data-i="' + k + '" aria-label="Watch channel ' + ch[0] + ", " + ch[1] + '"><div class="c"><i>' + ch[0] + "</i>" + ch[1] + '</div><div class="lane">';
      for (var t = from + 1000; t < from + span * MIN;) { var a = at(k, t), l = Math.max(0, (a.start - from) / MIN / span * 100), r = Math.min(100, (a.end - from) / MIN / span * 100); h += '<span class="' + (a.start <= now && now < a.end ? "now" : "") + '" style="left:' + l + "%;width:" + (r - l) + '%">' + (span === 60 ? esc(a.s[0]) : name(a.s)) + "</span>"; t = a.end + 1000; }
      h += "</div></button>"; });
    $("grid").innerHTML = h + '<div class="nl" style="left:calc(' + (innerWidth <= 640 ? 118 : 154) + "px + (100% - " + (innerWidth <= 640 ? 128 : 164) + "px) * " + (now - from) / MIN / span + ')"></div>';
    mark();
  }
  paint(); setInterval(paint, 30000); addEventListener("resize", function () { clearTimeout(rz); rz = setTimeout(paint, 200); });
  $("list").onclick = function (e) { var r = e.target.closest(".row"); if (r && picking) { src = +r.dataset.s; sources(false); play(); banner(); return say("<b>" + SRC[src][0] + ".</b> " + SRC[src][2]); } if (r) tune(+r.dataset.i, 1); };
  $("grid").onclick = function (e) { var r = e.target.closest(".gr[data-i]"); if (!r) return; list(0); tune(+r.dataset.i, 1); tv.scrollIntoView({ block: "center" }); };
  $("up").onclick = function () { list(0); tune(cur + 1); }; $("dn").onclick = function () { list(0); tune(cur - 1); }; $("chs").onclick = function () { if (!on) power(); list(!tv.classList.contains("open")); };
  // The list lies over the picture, as on a TV; on a phone it is always under it.
  function list(y) { if (picking) sources(false); tv.classList.toggle("open", !!y); $("chs").setAttribute("aria-expanded", !!y); if (!y) banner(); }
  document.querySelector(".seg").onclick = function (e) { if (e.target.dataset.l) { if (!on) power(); setLook(e.target.dataset.l, 1); } };
  $("pw").onclick = power;
  var sx = null, sy; $("screen").onpointerdown = function (e) { sx = e.clientX; sy = e.clientY; };
  $("screen").onpointerup = function (e) { if (sx === null) return; var d = e.clientX - sx; sx = null; if (!on) return power(); if (Math.abs(d) > 40 && Math.abs(d) > Math.abs(e.clientY - sy)) { list(0); tune(cur + (d < 0 ? 1 : -1)); } else list(!tv.classList.contains("open")); };
  $("screen").onpointercancel = function () { sx = null; };
  addEventListener("keydown", function (e) { if (e.metaKey || e.ctrlKey || e.altKey) return; if (/^[2-9]$/.test(e.key)) tune(+e.key - 2, 1); else if (tv.contains(document.activeElement) && (e.key === "ArrowUp" || e.key === "ArrowDown")) { e.preventDefault(); tune(cur + (e.key === "ArrowUp" ? 1 : -1)); } });
  document.addEventListener("visibilitychange", function () { if (document.hidden) v.pause(); else if (on && !frugal) play(1); });
  // The Sources screen: tap a kind and see the app's own setup steps, then what you get.
  var KIND = [
    ["Plex", "Sign in · your shows", [["Signed in to Plex", "Scan a code on the TV, or tap on your phone"], ["Found your server", "At home, or away"], ["Reading your library", "42 shows · 2,310 episodes · 180 movies"], ["Making your channels", "Networks, mixes and a channel per show"]], "48 channels from your Plex", "Made from your own library, playing around the clock. New shows join by themselves."],
    ["Jellyfin", "Sign in · your shows", [["Signed in to Jellyfin", "Quick Connect, or your username and password"], ["Found your server", "At home, or away"], ["Reading your library", "42 shows · 2,310 episodes · 180 movies"], ["Making your channels", "Networks, mixes and a channel per show"]], "48 channels from your Jellyfin", "Made from your own library, playing around the clock. New shows join by themselves."],
    ["Playlist link", "Paste an .m3u link", [["Pasted your link", "Any channel list in the .m3u format"], ["Read the channels", "Their numbers, names and logos"], ["Added the TV guide", "When the list has one"]], "Your list, as TV", "Flip it, search it, see what's on."],
    ["Channel server", "Tunarr, ErsatzTV", [["Looked on your network", "No address to type"], ["Found your server", "Tunarr or ErsatzTV"], ["Got your channels", "With the schedule you made"]], "The channels you built", "On your TV and your phone, with the full guide."],
    ["Free classics", "Old films, always on", [["Nothing to connect", "They're there when you open the app"]], "6 channels of classic films", "Public-domain films, so you can try it before connecting anything."]];
  var tg = 0;
  function connect(i, now) {
    var q = KIND[i], g = ++tg, box = $("tunein");
    [].forEach.call($("kinds").children, function (b, n) { b.setAttribute("aria-pressed", n === i); });
    box.innerHTML = '<div class="eb">' + (now ? "" : "Tuning in · ") + q[0] + "</div>" + q[2].map(function (s) { return '<div class="st"><i></i><b>' + s[0] + "</b><span>" + s[1] + "</span></div>"; }).join("") + '<div class="air"><small>ON THE AIR</small><b>' + q[3] + "</b><span>" + q[4] + "</span></div>";
    var all = box.querySelectorAll(".st,.air");
    [].forEach.call(all, function (e, n) { function y() { if (g !== tg) return; e.classList.add("y"); if (e.firstChild.tagName === "I") e.firstChild.textContent = "✓"; } if (now || calm) y(); else setTimeout(y, 350 + n * 650); });
  }
  $("kinds").innerHTML = KIND.map(function (q, i) { return '<button class="kd" data-k="' + i + '"><b>' + q[0] + "</b><span>" + q[1] + "</span></button>"; }).join("");
  $("kinds").onclick = function (e) { var b = e.target.closest(".kd"); if (!b) return; connect(+b.dataset.k); if (innerWidth <= 640) $("tunein").scrollIntoView({ block: "nearest" }); };
  connect(0, true);
  if ("IntersectionObserver" in window && !calm) { var seen = new IntersectionObserver(function (es) { if (es[0].isIntersecting) { seen.disconnect(); connect(0); } }, { threshold: .45 }); seen.observe($("add")); }
  setLook("crt"); play(1); banner(9000);
})();
