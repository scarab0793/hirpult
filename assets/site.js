(function(){
"use strict";
var d=document,root=d.documentElement;
// régi #/article/<id> linkek átirányítása
var m=location.hash.match(/^#\/article\/(.+)$/);
if(m){try{location.replace("/cikk/"+encodeURIComponent(decodeURIComponent(m[1]))+"/")}catch(e){}}
// téma
var tb=d.getElementById("theme");
function setTheme(t){root.setAttribute("data-theme",t);try{localStorage.setItem("hp-theme",t)}catch(e){}}
if(tb)tb.addEventListener("click",function(){setTheme(root.getAttribute("data-theme")==="dark"?"light":"dark")});
// link másolása
d.querySelectorAll("[data-copy]").forEach(function(b){b.addEventListener("click",function(){
 var u=b.getAttribute("data-copy");
 (navigator.clipboard?navigator.clipboard.writeText(u):Promise.reject()).then(function(){var o=b.textContent;b.textContent="Másolva ✓";setTimeout(function(){b.textContent=o},1800)},function(){prompt("Link:",u)});
});});
// keresés
function norm(s){return String(s||"").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g,"").replace(/ő/g,"o").replace(/ű/g,"u")}
var res=d.getElementById("results");
if(res){
 var inp=d.getElementById("q"),status=d.getElementById("rstatus"),idx=null;
 var esc=function(s){return String(s).replace(/[&<>"]/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]})};
 var run=function(){
  var q=norm(inp.value).trim();
  if(!idx){status.textContent="Betöltés…";return}
  if(q.length<2){res.innerHTML="";status.textContent="Írjon be legalább két karaktert.";return}
  var words=q.split(/\s+/),out=[];
  for(var i=0;i<idx.length&&out.length<80;i++){var e=idx[i],ok=true;for(var w=0;w<words.length;w++){if(e.n.indexOf(words[w])<0){ok=false;break}}if(ok)out.push(e)}
  status.textContent=out.length?out.length+" találat"+(out.length>=80?" (az első 80)":""):"Nincs találat.";
  res.innerHTML=out.map(function(e){return '<li><span class="kicker" data-r="'+esc(e.k)+'">'+esc(e.r)+'</span> <span class="meta" style="display:inline-flex">'+esc(e.d)+'</span><br><a href="'+esc(e.u)+'">'+esc(e.t)+'</a><p>'+esc(e.s)+'</p></li>'}).join("");
 };
 var qs=new URLSearchParams(location.search).get("q");if(qs)inp.value=qs;
 inp.addEventListener("input",function(){run();try{history.replaceState(null,"","?q="+encodeURIComponent(inp.value))}catch(e){}});
 fetch("/search-index.json").then(function(r){return r.json()}).then(function(j){idx=j.map(function(e){e.n=norm(e.t+" "+e.s+" "+e.r);return e});run()}).catch(function(){status.textContent="A keresési index nem tölthető be."});
 inp.focus();
}
// időjárás
var wx=d.getElementById("wxg");
if(wx){
 var CITIES=[["Budapest",47.4979,19.0402],["Debrecen",47.5316,21.6273],["Miskolc",48.1035,20.7784],["Szeged",46.253,20.1414],["Pécs",46.0727,18.2328],["Győr",47.6875,17.6504],["Nyíregyháza",47.9554,21.7167],["Siófok",46.9049,18.052]];
 var WC=function(c){return c==0?"Derült":c<=3?"Felhős":c<=48?"Köd":c<=67?"Eső":c<=77?"Havazás":c<=82?"Zápor":"Zivatar"};
 var lats=CITIES.map(function(c){return c[1]}).join(","),lons=CITIES.map(function(c){return c[2]}).join(",");
 fetch("https://api.open-meteo.com/v1/forecast?latitude="+lats+"&longitude="+lons+"&current=temperature_2m,weather_code,wind_speed_10m&daily=temperature_2m_max,temperature_2m_min,precipitation_sum&timezone=Europe%2FBudapest&forecast_days=1")
 .then(function(r){if(!r.ok)throw 0;return r.json()})
 .then(function(j){var arr=Array.isArray(j)?j:[j];wx.innerHTML=arr.map(function(x,k){var c=x.current;return '<article class="wxc"><b>'+CITIES[k][0]+'</b><span class="wt">'+Math.round(c.temperature_2m)+'°C</span><small>'+WC(c.weather_code)+' · szél '+Math.round(c.wind_speed_10m)+' km/h</small><small>Ma: '+Math.round(x.daily.temperature_2m_min[0])+'…'+Math.round(x.daily.temperature_2m_max[0])+'°C · csapadék '+x.daily.precipitation_sum[0]+' mm</small></article>'}).join("")})
 .catch(function(){wx.innerHTML='<p class="empty">Az élő előrejelzés most nem tölthető be. Próbálja később, vagy nézze meg a <a href="https://www.met.hu/idojaras/elorejelzes/index.php" target="_blank" rel="noopener">HungaroMet előrejelzését</a>.</p>'});
}
})();
