export const CATEGORY_KEYWORDS = {
  Roads: ['road','street','footpath','sidewalk','tar','asphalt','crack','uneven'],
  Potholes: ['pothole','crater','hole','bump','manhole'],
  Streetlights: ['streetlight','street light','lamp','dark street','no light','light not working'],
  Drainage: ['drain','drainage','sewage','sewer','clogged','overflow','waterlogging','flood'],
  Garbage: ['garbage','waste','trash','dustbin','dump','litter','sanitation'],
  'Water Supply': ['water','pipeline','tap','leakage','leak','supply','borewell','contaminated'],
  Electricity: ['electric','power','transformer','wire','current','voltage','blackout','outage'],
  'Public Safety': ['safety','crime','theft','harassment','unsafe','accident','dangerous','stray'],
  Parks: ['park','tree','garden','playground','bench'],
};
export const DEPT_MAP = {
  Roads: 'Roads & Infrastructure Dept', Potholes: 'Roads & Infrastructure Dept', Streetlights: 'Street Lighting Division', Drainage: 'Drainage & Sewage Board', Garbage: 'Sanitation & Waste Mgmt', 'Water Supply': 'Water Supply Board (BWSSB)', Electricity: 'Electricity Board (BESCOM)', 'Public Safety': 'Public Safety & Enforcement', Parks: 'Parks & Horticulture', Other: 'General Grievance Cell'
};
function tokenize(t){ return (t||'').toLowerCase().replace(/[^a-z0-9 ]/g,' ').split(/\s+/).filter(w=>w.length>2); }
export function textSimilarity(a,b){ const A=new Set(tokenize(a)), B=new Set(tokenize(b)); if(!A.size||!B.size) return 0; let inter=0; A.forEach(w=>{ if(B.has(w)) inter++; }); return inter/Math.sqrt(A.size*B.size); }
export function detectLanguage(text){
  if(/[\u0900-\u097F]/.test(text||'')) return {code:'hi', name:'Hindi (Devanagari)', confidence:0.94};
  if(/[\u0B80-\u0BFF]/.test(text||'')) return {code:'ta', name:'Tamil', confidence:0.92};
  if(/[\u0C00-\u0C7F]/.test(text||'')) return {code:'te', name:'Telugu', confidence:0.91};
  if(/[\u0C80-\u0CFF]/.test(text||'')) return {code:'kn', name:'Kannada', confidence:0.93};
  const hindiWords=['hai','nahi','pani','sadak','bijli','kचरा','bahut','kharab'];
  const lower=(text||'').toLowerCase();
  if(hindiWords.some(w=>lower.includes(w))) return {code:'hi', name:'Hindi (Roman)', confidence:0.78};
  return {code:'en', name:'English', confidence:0.96};
}
export function classify(text){
  const lower=(text||'').toLowerCase(); let best='Other', bestScore=0, scores={};
  for(const [cat, kws] of Object.entries(CATEGORY_KEYWORDS)){ let s=0; kws.forEach(k=>{ if(lower.includes(k)) s+= k.includes(' ')?2:1; }); scores[cat]=s; if(s>bestScore){bestScore=s; best=cat;} }
  const severityWords={critical:['dangerous','accident','injured','collapse','electrocution','severe','emergency','death','fire','burst'], high:['major','broken','overflow','flooding','no water','no power','blocked'], medium:['leak','crack','dim','irregular','delay'], low:['minor','small','slight','cleaning']};
  let severity='Medium';
  if(severityWords.critical.some(w=>lower.includes(w))) severity='Critical'; else if(severityWords.high.some(w=>lower.includes(w))) severity='High'; else if(severityWords.low.some(w=>lower.includes(w))) severity='Low';
  const confidence = bestScore===0?0.52: Math.min(0.97, 0.62+bestScore*0.09);
  return {category:best, severity, confidence:+confidence.toFixed(2), scores};
}
export function priorityScore({severity, category, reportCount=1, daysOpen=0, text=''}){
  const sevMap={Critical:96, High:78, Medium:54, Low:32};
  const safety = sevMap[severity]||54;
  const impactMap={'Public Safety':92, 'Water Supply':88, Electricity:85, Drainage:82, Roads:76, Potholes:74, Garbage:62, Streetlights:68, Parks:45, Other:50};
  const publicImpact = impactMap[category]||55;
  const duration = Math.min(100, 30 + daysOpen*9);
  const infraMap={'Water Supply':90, Electricity:88, Roads:84, Drainage:80, 'Public Safety':86, Potholes:72, Streetlights:64, Garbage:58, Parks:40, Other:50};
  const infrastructure = infraMap[category]||55;
  const reports = Math.min(100, 22 + reportCount*16);
  const total = Math.round(safety*0.30 + publicImpact*0.25 + duration*0.15 + infrastructure*0.15 + reports*0.15);
  const level = total>=80?'Critical': total>=62?'High': total>=42?'Medium':'Low';
  return {score:total, level, factors:{safety, publicImpact, duration, infrastructure, reports, weights:{safety:30, publicImpact:25, duration:15, infrastructure:15, reports:15}}};
}
export function geoProximity(lat1,lng1,lat2,lng2){ if(!lat1||!lat2) return 0.3; const R=6371; const dLat=(lat2-lat1)*Math.PI/180; const dLng=(lng2-lng1)*Math.PI/180; const a=Math.sin(dLat/2)**2+Math.cos(lat1*Math.PI/180)*Math.cos(lat2*Math.PI/180)*Math.sin(dLng/2)**2; const km=2*R*Math.asin(Math.sqrt(a)); if(km<0.3) return 1; if(km<1) return 0.85; if(km<2.5) return 0.62; if(km<5) return 0.35; return 0.08; }
export function matchScore(newC, existing){ const ts=textSimilarity((newC.title||'')+' '+(newC.description||''), (existing.title||'')+' '+(existing.description||'')); const geo=geoProximity(newC.lat,newC.lng,existing.lat,existing.lng); const catCompat = newC.category===existing.category?1: (DEPT_MAP[newC.category]===DEPT_MAP[existing.category]?0.55:0.12); const M=0.50*ts+0.30*geo+0.20*catCompat; return {M:+M.toFixed(3), textSimilarity:+ts.toFixed(3), geoProximity:+geo.toFixed(3), categoryCompatibility:catCompat}; }
