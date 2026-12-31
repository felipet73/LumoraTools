"""Standalone review sheet with selectable 3D projection, storeys and signed actions."""

import json

from .frame_stability import stories
from .frame_benchmark import design_factors


def render(model):
    study = model.get("comparison", {})
    if study.get("reports"):
        from .frame_benchmark import matrix

        detail = {key: study[key] for key in ("revision", "sources", "limits", "summary", "stats")}
        detail["matches"] = study.get("matches", [])
        detail["seismic"] = study.get("seismic", [])
        detail["shapes"] = [r.get("shapes", []) for r in study["reports"]]
        detail["periods"] = [r.get("periods", []) for r in study["reports"]]
        detail["matrix"] = list(matrix(model, study))
        model = dict(model, comparison=detail)
    from .frame_design import stations, correction

    result = model["result"]
    if result.get("memberSpectrum"):
        result = dict(result)
        result["samples"] = stations(result, model["bars"])
        del result["memberSpectrum"]
        model = dict(model, result=result, correction=correction(model))
    # The data island must remain inert for arbitrary object names and imported labels.
    payload = json.dumps(
        dict(model, stability=stories(model), designFactors=design_factors(model)), ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).replace("<", "\\u003c")
    return PAGE.replace("FRAME_PAYLOAD", payload)


PAGE = """<!doctype html>
<html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Lumora · Pórtico espacial</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#edf2f4;color:#153147;font:14px/1.5 system-ui,sans-serif}
main{max-width:1220px;margin:auto;padding:22px}header{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px}
b{color:#0c706a;letter-spacing:.1em;font-size:12px}h1,h2,p{margin:0 0 8px}h1{font-size:29px;letter-spacing:-.05em}h2{font-size:18px}
small{color:#496577}section,article{padding:18px;background:white;border:1px solid #d8e4e9;border-radius:14px;margin:12px 0;min-width:0}
#metrics,nav,.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
#metrics>div{background:#fff;border:1px solid #d8e4e9;padding:11px 16px;border-radius:12px;flex:1 0 125px}
strong{font-size:20px;display:block}.layout{display:grid;grid-template-columns:1.25fr 1fr;gap:12px}
article{color:white;background:#102c40;border:none}article small{color:#bbd6df}
.row{justify-content:space-between}select,button{padding:8px 12px;color:inherit;background:transparent;font:inherit;font-weight:600;border:1px solid #92acb9;border-radius:8px;max-width:100%;cursor:pointer}
option{color:#163248;background:white}#diagram{width:100%;display:block;margin:8px 0}line{cursor:pointer}line:hover,line:focus{stroke:#fbb76d}
#lateralRows tr[data-status="Revisar"],#diff tr[data-status="Revisar"]{background:#ffebdc;color:#803400}
#lateralRows tr[data-status="Pendiente"],#diff tr[data-status="Pendiente"]{background:#f2f3f6;color:#475569}
#diff button{padding:2px 6px;border:none;color:#0b655f;text-decoration:underline}
#reviewFilters nav{margin:10px 0}#reviewFilters button:disabled{opacity:.5;cursor:default}
#legend{font-size:12px;color:#b2d5dd}aside{padding:10px 14px;border-left:3px solid #d77b26;background:#fff4df;margin:8px 0;overflow-wrap:anywhere}
.scroll{overflow:auto;max-height:420px}table{font-size:13px;width:100%;border-collapse:collapse;text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
td,th{padding:7px 9px;border-bottom:1px solid #e2eaec}th{background:#ebf4f6;position:sticky;top:0}td:first-child,th:first-child{text-align:left}
tr[data-bar]{cursor:pointer}tr[data-bar]:hover,tr.on{background:#def5f0}
#plateMap{display:block;width:100%;background:#edf4f7;border-radius:10px}
#plateMap rect{stroke:white;stroke-width:1.5;cursor:pointer}
#plateMap rect.picked,#plateMap rect:hover,#plateMap rect:focus{stroke:#0b3a50;stroke-width:4}
#plateRange{font-weight:600}#platePart{font-size:16px;margin:12px 0 6px}
#member{margin:8px 0;width:100%;font-size:16px}#info{color:#12645e;padding:9px 0}
summary{cursor:pointer;font-weight:650;padding:8px 0}
@media(max-width:860px){main{padding:10px}.layout{display:block}section,article{padding:12px}}
@media print{main{padding:0}.scroll{overflow:visible;max-height:none}button{display:none}body{font-size:11px}
td,th{padding:3px 5px;font-size:9px}article{print-color-adjust:exact}tr,article{break-inside:avoid}.layout{display:grid}section{break-inside:auto}}
</style>
<main>
<header><div><b>LUMORA &nbsp; / &nbsp; BLENDER</b><h1>Modelo analítico estructural</h1></div><button onclick="window.print()">Imprimir memoria</button></header>
<p>Estudio preliminar de primer orden · Verificar hipótesis y resultados antes de diseñar. Sin autorización para construcción.</p>
<div id="metrics"></div>
<div class="layout">
<article>
<div class="row"><h2>Ejes y conexiones</h2><select id="floor" aria-label="Plano"><option value="all">Vista espacial</option></select></div>
<svg id="diagram" viewBox="0 0 560 360" role="group" aria-label="Seleccionar barra"></svg>
<div id="legend">● Nudo &nbsp; <span style="color:#ffae66">■</span> Apoyo o barra activa &nbsp; · &nbsp; Áreas tributarias en planta</div>
<small>Selecciona una barra para revisar sus esfuerzos.</small>
</article>
<section>
<b>SECCIÓN Y ENVOLVENTES</b><select id="member" aria-label="Barra"></select>
<div id="info"></div><div id="values" class="scroll"></div>
<div id="demand" hidden><h3>Amplitudes sísmicas locales ±CQC · X e Y</h3>
<div id="sample" class="scroll"></div><small>Sin gravedad. El diseño recupera los esfuerzos en las caras físicas y agrega gravedad en las combinaciones 5 y 7.</small></div>
<small>Valores firmados en ejes locales. N positivo a tracción. V en kN, momentos y torsión en kN·m. Entre paréntesis figura la combinación.</small>
</section></div>
<section id="plates" hidden><h2>Muros y losas · resultantes por lámina</h2>
<nav><select id="plateZ" aria-label="Nivel"></select><select id="plateField" aria-label="Componente"></select>
<select id="plateLoad" aria-label="Caso o combinación"></select><select id="plateSource" aria-label="Motor de la lámina"></select></nav>
<div class="layout"><div><svg viewBox="0 0 600 320" id="plateMap" role="group" aria-label="Elegir lámina"></svg>
<small><span id="plateAxes"></span> &nbsp; · &nbsp; <b style="color:#166db6">Azul −</b> &nbsp; <b style="color:#ac470e">Naranja +</b> · Gris sin dato. Escala simétrica por vista.</small></div>
<div><p id="plateRange"></p><strong id="platePart"></strong><p id="plateXY"></p><div id="plateDetail" class="scroll"></div>
<p>Selecciona una celda. La selección inicial señala la mayor magnitud de esta vista.</p>
<small>Promedios de celda. M positivo indica tracción en la cara negativa. Comprueba convergencia y máximos locales.</small></div></div>
<div id="refineStudy" hidden><h3>Control de malla · Blender</h3>
<p id="refSummary"></p><div id="refHistory" class="scroll"></div>
<p><label>Franja de control <select id="refZone"></select></label> <button id="refWorst">Ver zona crítica</button></p>
<div id="contacts" class="scroll"></div><p id="refMessage"></p><div class="scroll" id="refChanges"></div>
<div id="solidStudy" hidden><h3>Submodelo sólido · HEX8</h3>
<p id="solidStatus"></p><p id="cutsStatus"></p>
<div class="scroll" id="cutTests"></div><div class="scroll" id="coupledTest"></div><div class="scroll" id="junctionTest"></div><div class="scroll" id="balancedTest"></div><div class="scroll" id="facesTest"></div><div id="solidSteps" class="scroll"></div>
<small>Uso de la tolerancia por control. Las medias y las bandas de ancho máximo igual al espesor
complementan la revisión de los máximos y mínimos de cada sección. El contraste de láminas
con otro motor no valida los sólidos.</small></div>
<div class="scroll" id="refBars"></div>
<small>Dos pasos consecutivos dentro de tolerancia en todas las franjas del anfitrión. 100 % indica el límite.
Las tracciones T usan un brazo de referencia e/2. N, Q y T en kN/m. M en kN·m/m.
Áreas por cara en mm². Verifica desarrollo, confinamiento, acople, cortante y punzonamiento antes de detallar.
Predimensionado · NEC-SE-HM 2015 y ACI 318S-14.</small></div>
<div id="meshSteel" hidden><h3>Armado preliminar · envolvente de Blender</h3>
<p id="meshHost"></p><div id="meshTable" class="scroll"></div>
<small>Pulsa una celda crítica para ver su combinación. U y V son los ejes indicados en el mapa. Áreas de acero en mm²/m.
El cálculo de tracción contempla la torsión concurrente. Revisa cortante, compresión, punzonamiento, bordes, empalmes y anclajes con el responsable estructural.</small></div></section>
<section><nav><h2>Resultados por caso</h2><select id="case" aria-label="Caso"></select></nav>
<p id="ends"></p><div id="actions" class="scroll"></div>
<h3>Reacciones en apoyos</h3><div id="reactions" class="scroll"></div></section>
<section id="levels"><h2>Pisos y respuesta estática</h2><p id="site"></p><div id="stories" class="scroll"></div>
<h3>P-Delta · estabilidad por piso</h3>
<p>Deriva media amplificada para sismo. Las verificaciones de barras usan el mayor factor por acción lateral. El predimensionado de láminas usa acciones de primer orden. Los esfuerzos para comparar con otros programas son de primer orden.</p>
<div id="stability" class="scroll"></div><p id="modes"></p>
<div id="shapeView" hidden><h3>Correspondencia de formas XY</h3>
<p id="shapeRule"></p><div id="modalPairs" class="scroll"></div>
<nav><label>Formas superpuestas <select id="modePair"></select></label>
<label>Planta <select id="modeFloor"></select></label></nav>
<svg id="motion" viewBox="0 0 820 320" width="100%" role="img" aria-label="Formas XY comparadas en planta"></svg>
<small>Gris · configuración inicial. Verde · Blender. Violeta · motor elegido con signo alineado. Desplazamientos amplificados con una escala común. Los grupos próximos requieren revisión de su subespacio.</small>
</div></section>
<section id="spectral" hidden><h2>Participación y espectro horizontal · NEC-SE-DS</h2>
<p id="spectralNote"></p>
<details><summary>Períodos y masa efectiva por modo</summary><div class="scroll" id="spectralModes"></div></details>
<h3>Masas centradas · primer orden</h3>
<div id="spectralBase" class="scroll"></div><div class="scroll" id="spectralStoreys"></div>
<small>Amortiguamiento del 5 %. CQC incluye interacción modal. SRSS sirve para contraste.
Revisa la cobertura de los modos significativos y las condiciones de aplicación de R.
La tabla de amplitudes por barra incluye P-Δ y combinación direccional.</small>
<p id="designNote"></p><p id="correction"></p>
<div id="columnReview" hidden>
<h3>Flexocompresión biaxial · columnas optimizadas</h3>
<p>La utilización se evalúa en el extremo y la combinación crítica de cada versión. El 100 % corresponde a la capacidad calculada. Verifica los controles pendientes y el detallado de los nudos.</p>
<div class="scroll" id="materials"></div><div class="scroll" id="columnStudy"></div>
</div></section>
<section id="eccentric" hidden><h2>Torsión accidental, P-Δ y direcciones</h2>
<div id="necNotes"></div>
<div id="necControls"><nav>
<label>Modos <select id="necMode"><option>CQC</option><option>SRSS</option></select></label>
<label>Excitación <select id="necSign"></select></label>
<label>Direcciones <select id="necRule"><option value="independent">Ejes no concurrentes</option><option value="srss">±√(Ex² + Ey²)</option></select></label></nav>
<p id="necSummary"></p><div class="scroll" id="necRows"></div>
<small>El signo indica el desplazamiento de las masas en la coordenada perpendicular. La razón de derivas se calcula con el 5 % inicial. Ax usa los desplazamientos de los extremos. El índice Qi usa la deriva elástica del centro de masas y la carga vertical sin mayorar.</small>
<h3>Envolvente de los cuatro casos</h3><div class="scroll" id="necEnvelope"></div>
<small>Máximos independientes por componente. Las derivas de borde incluyen 0,75 R y P-Δ. Mz se mide respecto al centro original del piso. Una celda sin resultado requiere revisar la estabilidad.</small></div></section>
<section id="parts179" hidden><h2>Superficies y conexiones</h2>
<p id="surfaceNote"></p><div class="scroll" id="surfaceTable"></div>
<div class="scroll" id="arms"></div></section>
<section><h2>Barras y tributación</h2><div id="bars" class="scroll"></div>
<details><summary>Coordenadas de los nudos</summary><div id="joints" class="scroll"></div></details>
<details><summary>Acciones de losa</summary><div id="slabs" class="scroll"></div></details>
</section>
<div id="femReview"></div>
<section id="lateral" hidden><h2>Derivas, cortante basal y participación modal</h2>
<small>Derivas medias de primer orden · 1000 ppm = 0,1 %. Cortante basal = −Σ reacciones horizontales.
En los grupos NEC se usa la flexibilidad de cada motor y el mismo posproceso espectral con P-Δ. Masa común XY · modos por objetivo de participación. Diferencia y margen de masa en puntos porcentuales. El ZIP incluye respuesta.csv.</small>
<nav><label>Motores <select id="lateralPair"></select></label>
<label>Modos o carga <select id="lateralCase"></select></label></nav>
<div id="lateralNotes"></div><div class="scroll" id="lateralRows"></div></section>
<section id="compare" hidden><h2>Comparación externa</h2><p id="summary"></p>
<div id="reviewFilters" hidden>
<p id="margin"></p>
<small>Deriva media de primer orden sin amplificar. Esfuerzos en la cara positiva de la sección. Pulsa una barra para localizarla. El ZIP incluye comparacion.csv y diseno.csv. Las combinaciones superponen esfuerzos de primer orden con su signo.</small>
<nav aria-label="Filtros de comparación">
<select id="pair" aria-label="Motores A y B"></select>
<select id="load" aria-label="Caso de carga"><option value="">Todos los casos básicos y servicio</option></select>
<select id="kind" aria-label="Magnitud"><option value="">Todas las magnitudes</option></select>
<select id="status" aria-label="Estado"><option value="">Todos los estados</option><option>Revisar</option><option>Pendiente</option><option>Dentro</option></select>
</nav>
<p id="formula"></p><nav><button id="prevDiff">Anterior</button><button id="nextDiff">Siguiente</button><span role="status" id="rangeDiff"></span></nav></div>
<div class="scroll" id="diff"></div></section>
<section><h2>Hipótesis y controles</h2><div id="warnings"></div><p id="method"></p>
<p>Hormigón normal, E = 4700 √f’c en MPa, ν = 0,20. Uniones rígidas, barras de Euler–Bernoulli. Muros de corte equivalentes de Timoshenko con área de cortante 5A/6 e inercia relativa de columnas. Se descuenta el volumen superpuesto y se distribuye el peso de cada pieza a lo largo de su eje. El peso de la zapata queda fuera del pórtico.</p>
<p>Se evalúan las acciones gravitatorias de NEC-SE-CG y, cuando se indica, el sismo estático equivalente de NEC-SE-DS por sentido independiente. El viento proviene de fuerzas manuales en cabeza de columnas. El cortante basal se reparte por masa tributaria nodal. Las derivas corresponden al promedio ponderado de cada piso. Verificar torsión, extremos, modos, componentes simultáneas, viento, efectos P-Δ, geotecnia, detallado y acciones adicionales.</p>
<details><summary>Factores aplicados y equilibrio</summary><div id="factors" class="scroll"></div><p id="balance"></p></details>
</section></main>
<script type="application/json" id="payload">FRAME_PAYLOAD</script>
<script>
const $=s=>document.getElementById(s), m=JSON.parse($('payload').textContent), r=m.result, nodes=m.nodes,bars=m.bars;
const fmt=(v,d=2)=>v==null?'—':v.toLocaleString('es-EC',{minimumFractionDigits:d,maximumFractionDigits:d});
function el(type,p,t){const a=document.createElement(type);a.textContent=t;p.append(a);return a}
function table(id,headers,rows){const p=$(id);p.replaceChildren();const t=el('table',p,''),head=t.createTHead().insertRow();headers.forEach(h=>el('th',head,h));const b=t.createTBody();for(const row of rows){const tr=b.insertRow();row.forEach(x=>el('td',tr,x))}return b}
function opt(id,key,name){$(id).add(new Option(name,key))}
const areas=Object.values(m.slabs).reduce((s,t)=>s+t.area,0);
for(const [t,v] of [['Nudos',nodes.length],['Barras',bars.length],['Apoyos',nodes.filter(n=>n.support).length],['Losa · m²',fmt(areas)],['D · kN',fmt(r.totals[0])],['L · kN',fmt(r.totals[1])]]){const a=el('div',$('metrics'),'');el('small',a,t);el('strong',a,v)}
bars.forEach((b,i)=>opt('member',i,'B'+(i+1)+' · '+b.name));
r.floors.forEach((f,i)=>opt('floor',f.z,'Planta '+(i+1)+' · '+fmt(f.z)+' m'));
Object.keys(r.cases).forEach(k=>opt('case',k,k));$('case').value='Servicio D+L';
function draw(){
 const z=$('floor').value,all=z==='all',pic=$('diagram');pic.replaceChildren();
 const proj=([a,b,c])=>all?[.87*(a-b),.42*(a+b)-c]:[a,-b];
 const xy=nodes.map(n=>proj(n.xyz)),xs=xy.map(v=>v[0]),ys=xy.map(v=>v[1]),lo=[Math.min(...xs),Math.min(...ys)],hi=[Math.max(...xs),Math.max(...ys)];
 const scale=Math.min(510/Math.max(.01,hi[0]-lo[0]),308/Math.max(.01,hi[1]-lo[1]));
 const at=p=>proj(p).map((v,i)=>[280,180][i]+scale*(v-(lo[i]+hi[i])/2));
 function svg(tag,attr){const v=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const k in attr)v.setAttribute(k,attr[k]);pic.append(v);return v}
 for(const c of m.shells||[]){
  if(all||c.nodes.every(i=>nodes[i].xyz[2]===+z))
   svg('polygon',{points:c.nodes.map(i=>at(nodes[i].xyz).join(',')).join(' '),fill:'#38a6df','fill-opacity':.18,stroke:'#65bdec','stroke-opacity':.55});
 }
 if(!all)bars.forEach((b,i)=>{if(b.start[2]!==+z)return;for(const p of b.patches)svg('polygon',{points:p.polygon.map(t=>at(t).join(',')).join(' '),fill:i===+$('member').value?'#ffac5c':b.axis?'#8e88ee':'#408ecc',opacity:.48})})
 bars.forEach((b,i)=>{if(!all&&(b.axis===2||b.start[2]!==+z))return;
 const [x1,y1]=at(b.start),[x2,y2]=at(b.end),picked=i===+$('member').value;
 const line=svg('line',{x1,y1,x2,y2,stroke:picked?'#ffab51':'#56d8c5','stroke-width':picked?6:3.5,tabindex:0,role:'button','aria-label':'B'+(i+1)+' '+b.name});
 line.onclick=()=>choose(i);line.onkeydown=e=>{if(e.key==='Enter')choose(i)};if(!all){const txt=svg('text',{x:(x1+x2)/2+5,y:(y1+y2)/2-6,fill:'#fff','font-size':12});txt.textContent='B'+(i+1)}
 })
 nodes.forEach((n,i)=>{if(!all&&n.xyz[2]!==+z)return;const [x,y]=at(n.xyz);if(n.support)svg('rect',{x:x-5,y:y-5,width:10,height:10,fill:'#ffae66'});else if(nodes.length<1000)svg('circle',{cx:x,cy:y,r:4,fill:'#def4ff'});if(nodes.length<32||(!all&&nodes.length<250)){const t=svg('text',{x:x+6,y:y-6,fill:'#c4deee','font-size':11});t.textContent='N'+(i+1)}})
}
function actions(){
 const b=bars[+$('member').value],co=r.cases[$('case').value],calc=M=>M.map(row=>fmt(row.reduce((v,x,i)=>v+x*co[i],0)));
 $('ends').textContent=b?'Acciones de extremo sobre la barra '+$('member').selectedOptions[0].text:'Modelo de láminas sin barras';
 const h=['Extremo','Fx kN','Fy kN','Fz kN','Mx kN·m','My kN·m','Mz kN·m'];
 if(b){const ends=calc(b.actions);
 table('actions',h,[['i · N'+(b.i+1),...ends.slice(0,6)],['j · N'+(b.j+1),...ends.slice(6)]]);}
 h[0]='Nudo';table('reactions',h,nodes.flatMap((n,i)=>n.support?[['N'+(i+1),...calc(n.reactions)]]:[]));
}
function choose(i){
 $('member').value=i;const b=bars[i];
 if($('floor').value!=='all'&&(b.axis===2||b.start[2]!==+$('floor').value))$('floor').value='all';
 $('info').textContent='N'+(b.i+1)+' → N'+(b.j+1)+' · '+fmt(b.length)+' m · '+fmt(b.b*1000,0)+' × '+fmt(b.h*1000,0)+' mm · '+fmt(b.area)+' m²';
 table('values',['Acción','Mín.','x m','Máx.','x m'],Object.entries(b.envelope).map(([k,p])=>[k,...[p.min,p.max].flatMap(a=>[fmt(a.value)+' ('+a.case+')',fmt(a.x)])]));
 const sample=r.samples?.[i];
 $('demand').hidden=!sample;
 if(sample)table('sample',['x m','N kN','Vy kN','Vz kN','T kN·m','My kN·m','Mz kN·m'],
 sample.map((row,j)=>[fmt(j*b.length/2),...row.map(v=>fmt(v))]));
 Array.from(body.rows).forEach((tr,j)=>tr.classList.toggle('on',i===j));actions();draw()
}
const body=table('bars',['Barra','Pieza','i','j','L m','b mm','h mm','Área m²','f’c MPa'],bars.map((b,i)=>['B'+(i+1),b.name,b.i+1,b.j+1,fmt(b.length),fmt(b.b*1000,0),fmt(b.h*1000,0),fmt(b.area),fmt(b.fc)]));
Array.from(body.rows).forEach((tr,i)=>{tr.dataset.bar=i;tr.onclick=()=>{choose(i);$('diagram').scrollIntoView({block:'center'})}});
table('joints',['Nudo','X m','Y m','Z m','Apoyo','Piezas'],nodes.map((n,i)=>['N'+(i+1),...n.xyz.map(v=>fmt(v,3)),n.support||'—',[...new Set(n.members)].join(', ')]));
table('slabs',['Losa','m²','D kPa','L kPa','Lr kPa','S kPa','R kPa'],Object.entries(m.slabs).map(([k,s])=>[k,fmt(s.area),...s.loads.map(v=>fmt(v))]));
$('site').textContent=r.seismic?'Cortante basal · X '+fmt(r.seismic.directions.x.base)+' kN · Y '+fmt(r.seismic.directions.y.base)+' kN':'Sin sismo · revisar cargas aplicadas';
table('stories',['Cota m','W kN','Fx kN','Fy kN','δx mm','δy mm','Deriva X %','Deriva Y %'],r.floors.map((f,i)=>[fmt(f.z),fmt(f.dead+f.storageWeight),...['x','y'].map(k=>fmt(r.seismic?.directions[k].rows[i].force)),...['x','y'].map(k=>f[k]?fmt(f[k].displacement*1000):'—'),...['x','y'].map(k=>f[k]?fmt(f[k].drift*100,3):'—')]));
table('stability',['Piso','Acción','h m','P kN','Pu kN','Caso Pu','V kN','Δ mm','Qi NEC','Q ACI','Factor','Deriva %'],m.stability.map(s=>[s.level,s.action,fmt(s.height),fmt(s.P),fmt(s.Pu),s.case,fmt(s.V),fmt(s.delta*1000,3),fmt(s.Qi,5),fmt(s.Qaci,5),s.factor?fmt(s.factor,4):'Fuera del método',s.drift==null?'—':fmt(s.drift*100,4)]));
if(m.stability.some(s=>s.factor==null))el('aside',$('warnings'),'Verificación de capacidad suspendida. Revisar estabilidad y cortantes de piso.');
$('method').textContent='Inercias relativas · vigas '+fmt(r.beamFactor)+' · columnas '+fmt(r.columnFactor)+' · '+(r.rigid?'Diafragma rígido por cota':'Sin diafragma rígido')+' · giro '+fmt(Math.atan2(m.basis[1],m.basis[0])*180/Math.PI)+'°';
m.warnings.forEach(w=>el('aside',$('warnings'),w));
table('factors',['Caso',...r.basis],Object.entries(r.cases).map(([k,v])=>[k,...v]));
$('balance').textContent='Residuo máximo de equilibrio · '+Math.max(...r.balance.slice(0,3)).toExponential(2)+' kN · '+Math.max(...r.balance.slice(3)).toExponential(2)+' kN·m';
if(r.modal?.percentages || r.spectrumPending){
 $('spectral').hidden=false;
 const design=r.nec?.design, trace=m.correction;
 if(design)$('designNote').textContent=design.pending||((design.active?'Dimensionamiento CQC':'Solo contraste')+
 ' · '+design.beams+' vigas · '+design.columns+' columnas · '+design.walls+' muros · '+design.excluded+' excluidos. Deriva crítica '+fmt(100*design.drift,3)+' % en piso '+design.level+' '+design.axis+' · '+design.outside+' excesos.');
 if(trace)$('correction').textContent='Deriva CQC '+fmt(trace.before*100,3)+' % → '+fmt(trace.after*100,3)+' %. '+trace.steps.join(' / ')+
 ' · '+trace.missing+' piezas sin armado · '+trace.pending+' controles por revisar.';
 if(trace?.columnStudies?.length){
   $('columnReview').hidden=false;
   const rows=[], totals=[];
   trace.columnStudies.forEach((s,i)=>{
     const a=s.materialsBefore,b=s.materialsAfter;
     totals.push([i+1,s.sections,s.layouts,fmt(a.steel)+' → '+fmt(b.steel),fmt(a.concrete,4)+' → '+fmt(b.concrete,4),
       fmt(100*s.beforeDrift,4)+' → '+fmt(100*s.afterDrift,4)]);
     for(const c of s.columns){
       for(const [label,v] of [['Antes',c.before],['Después',c.after]]){
         rows.push([i+1,c.host,label,fmt(v.x,0)+' × '+fmt(v.y,0),v.bars+' Ø'+v.diameter,
           'Ø'+v.tie+' cada '+v.pitch,fmt(v.kg),'N'+v.node+' · '+v.case,fmt(v.Pu),fmt(v.Mx),fmt(v.My),
           v.ratio==null?'Pendiente':fmt(100*v.ratio)+' %']);
       }
     }
   });
   table('materials',['Paso','Configuraciones','Armados examinados','Acero total kg','Hormigón total m³','Deriva máx. %'],totals);
   table('columnStudy',['Paso','Columna','Versión','Sección mm','Barras','Estribos mm','Acero kg','Nudo y caso','Pu kN','Mx kN·m','My kN·m','Uso'],rows);
 }
 const d=r.modal, sp=r.spectrum;
 const note=d?.percentages?d.method+' · '+d.periods.length+' modos · masa X '+fmt(d.coverage[0])+' % · Y '+fmt(d.coverage[1])+' % · objetivo '+fmt(d.target)+' % · '+(d.reached?'alcanzado':'pendiente'):'';
 $('spectralNote').textContent=note+' '+(r.spectrumPending||'');
 let x=0,y=0;
 table('spectralModes',['Modo','T (s)','Sa (g)','X (%)','Y (%)','Σ X (%)','Σ Y (%)'],(d?.percentages||[]).map(([a,b],i)=>{
   x+=a;y+=b;return [i+1,fmt(d.periods[i],5),fmt(sp?.Sa[i],4),fmt(a,3),fmt(b,3),fmt(x,3),fmt(y,3)]
 }));
 if(sp){
   const base=[],stories=[];
   for(const [axis,v] of Object.entries(sp.directions))for(const method of ['CQC','SRSS']){
     const c=v[method],label=axis.toUpperCase()+' · '+method;
     base.push([label,fmt(v.static),fmt(v.minimumBase),fmt(c.elasticBase),fmt(c.reducedBase),fmt(c.adjustment,4),fmt(c.base)]);
     r.floors.forEach((f,i)=>stories.push([label,fmt(f.z,3),fmt(c.forces[i]),fmt(c.shears[i]),fmt(c.moments[i]),fmt(1000*c.displacements[i]),fmt(100*c.elasticDrifts[i],4),fmt(100*c.drifts[i],4)]));
   }
   table('spectralBase',['Eje · método','Estático kN','Mínimo kN','Elástico kN','Reducido kN','Ajuste ×','Basal kN'],base);
   table('spectralStoreys',['Eje · método','Cota m','Fuerza kN','Cortante kN','Vuelco kN·m','Despl. mm','Deriva elástica %','Amplificada %'],stories);
 }
}
if(r.nec){
 $('eccentric').hidden=false;
 r.nec.warnings.forEach(text=>el('aside',$('necNotes'),text));
 const sign=$('necSign'), rule=$('necRule'), method=$('necMode');
 Object.keys(r.nec.cases).forEach(k=>opt('necSign',k,k));
 $('necControls').hidden=!sign.options.length;
 function drawNec(){
   const key=method.value, c=r.nec.cases[sign.value], pct=v=>v==null?'—':fmt(v*100,4);
   $('necSummary').textContent=c.modes+' modos · X '+fmt(c.coverage[0])+' % · Y '+fmt(c.coverage[1])+' % · mínimo basal '+fmt(100*r.nec.minimum,0)+' %';
   table('necRows',['Cota m','e m','Razón','Ax','P kN','V inicial kN','Qi','fP-Δ','Cortante kN','Vuelco kN·m','Mz kN·m','Borde − %','Borde + %'],c.rows.map(f=>{
     const s=f[key];
     return [fmt(f.z),fmt(f.e,4),fmt(f.ratio,3),fmt(f.Ax,3),fmt(f.P),fmt(s.firstShear),fmt(s.q,4),fmt(s.factor,4),fmt(s.shear),fmt(s.moment),fmt(s.torque),pct(s.low),pct(s.high)]
   }));
   table('necEnvelope',['Cota m','Vx kN','Vy kN','Vuelco por X kN·m','Vuelco por Y kN·m','Mz kN·m','Deriva X %','Deriva Y %'],r.nec.combined[key][rule.value].map(f=>
     [fmt(f.z),fmt(f.x.shear),fmt(f.y.shear),fmt(f.x.moment),fmt(f.y.moment),fmt(f.torque),pct(f.x.drift),pct(f.y.drift)]));
 }
 sign.onchange=rule.onchange=method.onchange=drawNec;
 if(sign.options.length)drawNec();
}
$('modes').textContent=r.modal?'Primeros períodos XY en s · '+r.modal.periods.slice(0,6).map(t=>fmt(t,5)).join(' / ')+'. Masas sísmicas nodales, flexibilidad lineal. Orden por período decreciente. Revisar formas modales próximas.':'Sin períodos XY de referencia.';
if(m.fem?.summary){
 const s=m.fem.summary;
 el('aside',$('femReview'),'Verificación del muro · '+s.outside+' fuera de límite · '+s.pending+' por revisar. La coincidencia entre motores no certifica el diseño.');
 for(const item of m.fem.rows.filter(v=>v.state==='FUERA'))el('aside',$('femReview'),item.host+' · '+item.item+' · '+item.detail);
}
const special=bars.flatMap((b,i)=>b.released||b.offset?[[('B'+(i+1)+' · '+b.name),...(b.offset||[0,0,0]).map(x=>fmt(1000*x,1)),...[4,5,10,11].map(d=>b.released?.includes(d)?'Libre':'Continuo')]]:[]);
if(r.interfaces?.length||special.length){
 $('parts179').hidden=false;
 if(special.length)table('arms',['Barra','X mm','Y mm','Z mm','My I','Mz I','My J','Mz J'],special);
 if(r.interfaces?.length){
  $('surfaceNote').textContent='Acoplamiento lineal con subestructuras Q4 compartidas. Acciones de interfaz obtenidas de desplazamientos, en ejes de planta. En el muro, u sigue la dirección indicada y M⊥ gira en el otro eje horizontal positivo. Las barras auxiliares de muro muestran solo la contribución débil y torsional. Las losas mantienen su reparto gravitatorio.';
  table('surfaceTable',['Interfaz','Pieza','Plano','Nudos'],r.interfaces.map((p,i)=>['S'+(i+1),p.name,p.kind==='slab'?'XY':p.axis?'YZ':'XZ',p.nodes.map(j=>'N'+(j+1)).join(' · ')]));
 }
}
if(m.comparison?.matches?.length){
 const study=m.comparison, modal=r.modal, list=[];
 $('shapeView').hidden=false;
 $('shapeRule').textContent='MAC ponderado por masa. Mínimo '+fmt(study.limits.mac,3)+'. Los períodos separados en un 0,5 % o menos se revisan en grupo.';
 study.matches.forEach((rows,j)=>rows.forEach((entry,i)=>{
  const label=study.sources[j+1]+' · '+(i+1)+' ↔ '+(entry.index??'—');
  if(entry.index&&modal.shapes[i])opt('modePair',j+','+i,label);
  list.push([study.sources[j+1],i+1,entry.index??'—',fmt(modal.periods[i],5),fmt(study.periods[j][entry.index-1],5),fmt(entry.mac,5),fmt(entry.subspace,5),entry.state]);
 }));
 table('modalPairs',['Motor','Modo Blender','Modo externo','T local (s)','T externo (s)','MAC','Subespacio','Estado'],list);
 r.floors.forEach((f,i)=>opt('modeFloor',i,'Piso '+(i+1)));
 function motion(){
  const svg=$('motion');svg.replaceChildren();
  if(!$('modePair').value)return;
  const [j,i]=$('modePair').value.split(',').map(Number), match=study.matches[j][i];
  const ids=r.floors[+$('modeFloor').value].ids;
  const shapes=[modal.shapes[i], study.shapes[j][match.index-1].map(v=>match.sign*v)];
  const delta=Math.max(...shapes.flat().map(Math.abs))||1;
  const xy=ids.map(n=>nodes[n].xyz), xs=xy.map(v=>v[0]), ys=xy.map(v=>v[1]);
  const cx=(Math.max(...xs)+Math.min(...xs))/2, cy=(Math.max(...ys)+Math.min(...ys))/2;
  const scale=Math.min(660/Math.max(1,Math.max(...xs)-Math.min(...xs)),190/Math.max(1,Math.max(...ys)-Math.min(...ys)));
  function add(tag,props){const v=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,x] of Object.entries(props))v.setAttribute(k,x);svg.append(v)}
  [null,...shapes].forEach((shape,k)=>{
   const pos={}, color=['#94a3b8','#008475','#7c3aed'][k];
   ids.forEach(n=>{
    const [x,y]=nodes[n].xyz, d=modal.spec.dofs.findIndex(([node])=>node===n);
    const shift=axis=>shape&&d>=0?shape[d+axis]*47/delta:0;
    pos[n]=[410+(x-cx)*scale+shift(0),160-(y-cy)*scale-shift(1)];
   });
   for(const b of bars)if(pos[b.i]&&pos[b.j]){
    const [x1,y1]=pos[b.i],[x2,y2]=pos[b.j];
    add('line',{x1,y1,x2,y2,stroke:color,'stroke-width':k?2.6:1.5,'stroke-dasharray':k===2?'8 5':'none'});
   }
   for(const [cx,cy] of Object.values(pos))add('circle',{cx,cy,r:k===2?3:5,fill:color});
  });
 }
 $('modePair').onchange=$('modeFloor').onchange=motion;motion();
}
const series=new Map(), basic=m.comparison?.matrix||[];
for(const row of basic){
 const [load,kind,name,id,x,field]=row;
 if(!['reaction','displacement','shell','section','wall','slab'].includes(kind)||!r.basis.includes(load))continue;
 const key=JSON.stringify([kind,id,x,field]);
 if(!series.has(key))series.set(key,{info:row.slice(1,7),cases:new Map()});
 series.get(key).cases.set(load,row[7]);
}
function* designRows(label){
 const terms=Object.entries(m.designFactors[label]);
 for(const {info,cases} of series.values()){
  const values=m.comparison.sources.map((_,j)=>terms.every(([c])=>cases.get(c)?.[j]!=null)?
    terms.reduce((sum,[c,k])=>sum+k*cases.get(c)[j],0):null);
  yield [label,...info,values];
 }
}
if(m.shells?.length){
 $('plates').hidden=false;
 const origin=c=>nodes[c.nodes[0]].xyz;
 const layer=c=>c.plane&&c.plane!=='XY'?'wall-'+c.name:String(origin(c)[2]);
 const layers=[...new Map(m.shells.map(c=>[layer(c),c])).values()].sort((a,b)=>origin(a)[2]-origin(b)[2]);
 layers.forEach(c=>opt('plateZ',layer(c),layer(c).startsWith('wall-')?'Muro · '+c.name:'Planta · '+fmt(origin(c)[2])+' m'));
 const baseFields=['Nxx','Nyy','Nxy','Mxx','Myy','Mxy','Qx','Qy'];
 baseFields.forEach((field,i)=>opt('plateField',i,field));
 $('plateField').value='3';
 const sources=m.comparison?.sources||['Blender'];
 sources.forEach((name,j)=>opt('plateSource',j,name));
 const names=new Set([...r.active,'Servicio D+L',...Object.keys(m.designFactors)]);
 for(const label of names)opt('plateLoad',label,Object.hasOwn(m.designFactors,label)?'Diseño · '+label:label);
 $('plateLoad').value='2';
 let selected;
 const ref=r.refinement;
 const usage=x=>fmt(x*10000/ref.percent,1)+' %';
 function zoneView(){
  const z=ref.zones[+$('refZone').value];
  const c=m.shells.find(c=>c.name===z.name);
  $('plateZ').value=layer(c);
  const last=z.history.at(-1);
  if(last){
   $('plateLoad').value=last.case;
   const k=['Nuu','Nvv','Nuv','Muu','Mvv','Muv','Qu','Qv'].indexOf(last.field);
   if(k>=0)$('plateField').value=String(k);
  }
  const ready=ref.stable.includes(z.name);
  $('refMessage').textContent=z.name+' · '+z.label+' · '+fmt(z.area,3)+' m² · '+Math.min(2,z.passes)+'/2 pasos estables. '+
     (ready?(z.detail||'Propuesta local por cara.'): 'Armado pendiente de convergencia del anfitrión.');
  table('refChanges',['Paso','Control','Acción','Caso','Anterior','Actual','Límite Δ','Criterio','Uso de medias','Uso local'],z.history.map((e,i)=>[i+1,e.metric,e.field,e.case,fmt(e.before,5),fmt(e.after,5),fmt(e.threshold,5),e.absolute?'Absoluto':'Relativo',e.mean?usage(e.mean.error):'—',usage(e.error)]));
  $('solidStudy').hidden=!z.solid;
  if(z.solid){
    const d=z.solid;
    $('solidStatus').textContent='Sólido · '+Math.min(2,d.passes)+'/2 pasos completos · margen '+fmt(ref.solid.margin,2)+' espesores. '+
      (d.reason||'')+(d.prism?' Vértices UV (m) · '+d.prism.map(p=>p.map(n=>fmt(n,4)).join(' / ')).join(' · '):d.marker?' Sección crítica en U '+fmt(d.marker[0],3)+' m y V '+fmt(d.marker[1],3)+' m.':'');
    $('cutsStatus').textContent='';
    $('junctionTest').replaceChildren();$('balancedTest').replaceChildren();$('coupledTest').replaceChildren();$('cutTests').replaceChildren();$('facesTest').replaceChildren();
    if(d.cuts){
      const f=ref.solid, e=d.radiusEffect?.control;
      $('cutsStatus').textContent='Radio de vanos '+fmt(z.radiusMm,2)+' mm · '+(f.source||'Hipótesis sin respaldo de obra')+
        (e?' · Cambio respecto a arista recta '+fmt(e.error*100,2)+' % en '+e.field+' · '+e.case:'')+
        '. Las variaciones son normalizadas. Umbral de fuerzas integradas '+fmt(f.transferKN,3)+' kN.';
      if(d.transition){
        const show=x=>fmt(x.cut*100,2)+' % entre cortes y '+fmt(x.jumpKN,3)+' kN de salto de cara';
        $('cutsStatus').textContent+=' Transición en apoyos y muros. '+(d.transition.previous?'Antes '+show(d.transition.previous)+'. ':'')+
          'Ahora '+show(d.transition.current)+'. Máximos en los tres cortes.';
      }
      const rate=x=>x?fmt(x.error*100,2)+' %':'—';
      table('cutTests',['Márgenes (e)','Divisiones','Medias','Bandas','Control','Componente','Caso','Fuerzas de cara','Fuerzas equilibradas'],
        d.sensitivity.map(x=>[x.start+' → '+x.end,x.divisions,rate(x.mean),rate(x.gauge),rate(x.control),x.control.field,x.control.case,rate(x.transfer),rate(x.balancedTransfer)]));
      if(f.coupled) {
        const rows=[d,...d.cuts].flatMap(c=>c.history.flatMap(r=>{
          const x=r.coupling;
          return x?[[c.margin,r.divisions,x.shells,x.bars,x.slaves,x.masters,
            ...[x.gapMm,x.forceKN,x.momentKNm,x.workKNm].map(n=>n.toExponential(2)),fmt(x.correctionMm,5),...(r.layersMm||[null,null]).map(v=>v==null?'—':fmt(v,3))]]:[];
        }));
        table('coupledTest',['Margen','Divisiones','Láminas','Barras','Nudos HEX8 unidos','Nudos maestros','Salto (mm)','Residuo (kN)','Residuo (kN·m)','Trabajo virtual (kN·m)','Ajuste (mm)','Capa inferior (mm)','Capa superior (mm)'],rows);
      }
      const junctions=[d,...d.cuts,...(d.sharp?[d.sharp]:[])].flatMap(c=>c.history.filter(r=>r.junction).map(r=>{
        const v=r.junction,b=r.border,delta=x=>x==null?'—':x.toExponential(3);
        return [c===d.sharp?'Arista recta':c.margin,r.divisions,v.members.join(' + '),fmt(v.unionM3,4),
          fmt(v.overlapM3,4),b.source||'—',b.cases??'—',b.nodes??'—',b.passed?'Dentro':b.reason,
          b.component||'—',b.case||'—',delta(b.deltaMm),delta(b.deltaRad),delta(b.coreMm),
          b.transfer?delta(100*b.transfer.error):'—'];
      }));
      if(junctions.length){
        $('cutsStatus').textContent+=' El borde se comprueba con otra solución global sobre la misma rigidez local. La convergencia del sólido se evalúa por separado.';
        table('junctionTest',['Margen','Divisiones','Piezas del núcleo','Unión (m³)','Solape (m³)','Borde externo','Combinaciones',
          'Nudos','Contraste de borde','Componente','Caso','Δ mm','Δ rad','Δ núcleo mm','Δ fuerza equilibrada (%)'],junctions);
      }
      const balanced=[d,...d.cuts].flatMap(c=>c.history.filter(r=>r.equilibrated).map(r=>{
        const q=r.equilibrated,xyz=values=>values.map(x=>fmt(x,3)).join(' / ');
        return [c.margin,r.divisions,fmt(r.joints.reduce((sum,j)=>sum+j.sharedM3,0),4),q.case,xyz(q.forceKN),xyz(q.momentKNm),
         xyz(q.centerM),xyz(q.meanKPa),q.component,fmt(q.peakKPa,2),q.peakCase,xyz(q.pointM),q.residualKN.toExponential(2),fmt(q.correctionKN,3),rate(r.balancedTransfer)];
      }));
      if(balanced.length) table('balancedTest',['Margen','Divisiones','Solape descontado (m³)','Caso','F XYZ (kN)','M XYZ (kN·m)',
        'Centro (m)','Media XZ/YZ/ZZ (kPa)','Pico','kPa','Caso pico','Punto (m)','Residuo (kN)','Corrección (kN)','Variación equilibrada'],balanced);
      table('facesTest',['Margen','Área de control (m²)','Cara (m²)','Caso de N','N (kN)','V (kN)','Salto máx. (kN)','Motivo'],
        [d,...d.cuts].map(c=>{const r=c.history.at(-1),face=r?.interface;
         return [c.margin,r?fmt(r.area,5):'—',...(face?[fmt(face.area,4),face.case,fmt(face.normal,3),fmt(face.shear,3),fmt(face.jump,3)]:Array(5).fill('—')),c.reason];}));
    }
    table('solidSteps',['Divisiones','Nudos','HEX8','Traslaciones','Medias','Bandas','Control','Acción','Caso','Anterior','Actual','Límite Δ'],d.history.map(s=>
      [s.divisions,s.nodes,s.cells,...(s.control?[usage(s.translation),usage(s.mean.error),usage(s.gauge.error),usage(s.control.error),
      s.control.metric+' '+s.control.field,s.control.case,fmt(s.control.before,4),fmt(s.control.after,4),fmt(s.control.threshold,4)]:Array(9).fill('—'))]));
  }
  $('refBars').replaceChildren();
  if(z.groups.length){
    const body=table('refBars',['Cara','Eje','Caso','Celda','Ancho mm','Demanda','Mínimo','Malla','Reposición','Adicional','Barras','As extra','ld mm','Revisión'],
     z.groups.map(g=>[g.face,g.axis,g.case,'',fmt(g.width,0),fmt(g.demand),fmt(g.minimum),fmt(g.credit),fmt(g.replacement),fmt(g.required),
     g.count?g.count+' Ø'+g.diameter:'—',fmt(g.provided),g.ld||'—',g.note||'Preliminar']));
    z.groups.forEach((g,i)=>el('button',body.rows[i].cells[3],'L'+g.cell).onclick=()=>{
     selected=g.cell-1;$('plateLoad').value=g.case;$('plateField').value=g.axis==='U'?'0':'1';$('plateSource').value='0';plot();
    });
  }
  if(z.criticalCell)$('refMessage').textContent+=' Extremo actual en L'+z.criticalCell+' · '+last.field+'.';
  selected=z.criticalCell?z.criticalCell-1:null;$('plateSource').value='0';plot();
 }
 if(ref){
  $('refineStudy').hidden=false;
  $('refSummary').textContent=ref.pending+' de '+ref.zones.length+' zonas de lámina pendientes · '+fmt(ref.percent,1)+' % · umbrales absolutos '+
    fmt(ref.mm,4)+' mm, '+fmt(ref.force,3)+' kN/m y '+fmt(ref.moment,3)+' kN·m/m. '+ref.reason;
  if(ref.local){
   const last=ref.history.at(-1);
   $('refSummary').textContent+=' · Disperso · '+last.dofs+' grados de libertad · frente máximo '+last.front+
    ' · '+(ref.zones.length-ref.meanPending)+'/'+ref.zones.length+' medias estables · '+(ref.zones.length-ref.pending)+'/'+ref.zones.length+' controles completos. El acero requiere estabilizar también los extremos.';
  }
  if(ref.solid){
    const d=ref.solid;
    $('refSummary').textContent+=' · Sólidos 3D con medias estables '+d.means+'/'+d.count+' y controles completos '+(d.count-d.pending)+'/'+d.count+'.';
  }
  if(m.bearings){
   $('refSummary').textContent+=' · '+m.bearings.links+' enlaces rígidos. Las caras verdes muestran la superficie neta de unión monolítica.';
   table('contacts',['Losa','Apoyo','Cota m','Área m²','Secciones','Nudos'],m.bearings.faces.map(f=>
    [f.slab,f.support,fmt(f.level,3),fmt(f.area,4),f.sections,f.points]));
  }
  table('refHistory',['Paso','Nudos','Celdas','Frente','Uso global','Uso local máx.','Medias estables','Completas','Zona crítica'],ref.history.map((s,i)=>[i||'Base',s.nodes,s.cells,s.front??'—',
    i?usage(s.translation):'—',i?usage(s.error):'—',s.means??'—',s.verified??'—',i?ref.zones[s.worst].name+' · '+ref.zones[s.worst].label:'—']));
  opt('refZone','','Seleccionar zona');
  ref.zones.forEach((z,i)=>opt('refZone',i,z.name+' · '+z.label+' · '+Math.min(2,z.passes)+'/2'+(z.solid?' · HEX8 '+Math.min(2,z.solid.passes)+'/2':'')));
  $('refZone').onchange=()=>{if($('refZone').value==='')$('refZone').value='0';zoneView()};
  $('refWorst').onclick=()=>{$('refZone').value=String(ref.history.at(-1).worst??0);zoneView()};
 }
 function plot(){
  const pic=$('plateMap'),load=$('plateLoad').value,k=+$('plateField').value,j=+$('plateSource').value;
  const unit=k>=3&&k<=5?'kN·m/m':'kN/m';
  const factors=r.cases[load]||r.basis.map(c=>+(c===load));
  const plane=layers.find(c=>layer(c)===$('plateZ').value).plane||'XY';
  const normal={XY:'+Z',XZ:'−Y',YZ:'+X'}[plane];
  const fields=plane==='XY'?baseFields:baseFields.map(t=>t.replaceAll('x','u').replaceAll('y','v'));
  fields.forEach((text,i)=>$('plateField').options[i].text=text);
  $('plateAxes').textContent='U = '+plane[0]+' →   V = '+plane[1]+' ↑   Normal '+normal;
  const cells=[];
  m.shells.forEach((c,i)=>{
   if(layer(c)!==$('plateZ').value)return;
   const x=origin(c)[plane==='YZ'?1:0],y=origin(c)[plane==='XY'?1:2];
   const byCase=series.get(JSON.stringify(['shell',c.id,null,fields[k]]))?.cases;
   const values=sources.map((_,s)=>{
    let sum=0;
    for(const [a,f] of factors.entries()){
     if(!f||!r.active.includes(r.basis[a]))continue;
     const value=s===0?c.resultants[k][a]:byCase?.get(r.basis[a])?.[s];
     if(value==null)return null;
     sum+=value*f;
    }
    return sum;
   });
   cells.push({x,y,c,i,values,v:values[j]});
  });
  const xmin=Math.min(...cells.map(o=>o.x)),xmax=Math.max(...cells.map(o=>o.x+o.c.dx));
  const ymin=Math.min(...cells.map(o=>o.y)),ymax=Math.max(...cells.map(o=>o.y+o.c.dy));
  const scale=Math.min(570/(xmax-xmin),298/(ymax-ymin)),cx=300-(xmin+xmax)*scale/2,cy=160+(ymin+ymax)*scale/2;
  const valid=cells.flatMap(o=>o.v==null?[]:[o.v]),peak=Math.max(0,...valid.map(Math.abs));
  $('plateRange').textContent=(valid.length?fmt(Math.min(...valid),4)+' a '+fmt(Math.max(...valid),4)+' '+unit:'Sin datos')+' · '+(cells.length-valid.length)+' pendientes';
  pic.replaceChildren();
  function shape(tag,attrs){
   const s=document.createElementNS(pic.namespaceURI,tag);
   for(const [key,v] of Object.entries(attrs))s.setAttribute(key,v);
   pic.append(s);return s;
  }
  function inspect(o){
   selected=o.i;
   for(const rect of pic.querySelectorAll('rect'))rect.classList.toggle('picked',rect.dataset.id===String(o.i));
   $('platePart').textContent='L'+(o.i+1)+' · '+o.c.name+' · '+fields[k];
   $('plateXY').textContent='Centro '+plane+' ('+fmt(o.x+o.c.dx/2)+', '+fmt(o.y+o.c.dy/2)+') m · e = '+fmt(o.c.t*1000,1)+' mm';
   table('plateDetail',['Motor',unit,'Δ con Blender'],sources.map((name,s)=>[name,o.values[s]==null?'Pendiente':fmt(o.values[s],5),s&&o.values[s]!=null?fmt(Math.abs(o.values[s]-o.values[0])<5e-6?0:o.values[s]-o.values[0],5):'—']));
   const draft=r.surfaceSteel?.find(d=>d.name===o.c.name);
   $('meshSteel').hidden=!draft;
   if(draft){
    $('meshHost').textContent=draft.name+' · fy '+fmt(draft.fy,0)+' MPa · recubrimiento '+fmt(draft.cover,0)+' mm · mínimo por eje '+fmt(100*draft.ratio,3)+' % · '+(draft.pending||'doble malla uniforme');
    const body=table('meshTable',['Cara','Dirección','Celda crítica','Caso','Demanda','Mínimo','Requerida','Ø / paso mm','Propuesta'],
     draft.groups.map(g=>[g.face,g.axis+' · '+plane[g.axis==='U'?0:1],'L'+g.cell,g.case,fmt(g.demand,1),fmt(g.minimum,1),fmt(g.required,1),'Ø'+g.diameter+' / '+g.spacing,fmt(g.provided,1)]));
    draft.groups.forEach((g,i)=>{
     const at=body.rows[i].cells[2];at.replaceChildren();
     el('button',at,'L'+g.cell).onclick=()=>{
      selected=g.cell-1;$('plateLoad').value=g.case;$('plateSource').value='0';
      const a=g.axis==='U'?0:1;
      $('plateField').value=String([a,3+a,2,5].reduce((p,k)=>Math.abs(g.actions[k])*(k>=3?1000/g.lever:.5)>Math.abs(g.actions[p])*(p>=3?1000/g.lever:.5)?k:p,a));
      plot();$('plateMap').scrollIntoView({block:'center'});
     };
    });
   }
  }
  for(const o of cells){
   const x=cx+scale*o.x,y=cy-scale*(o.y+o.c.dy),width=o.c.dx*scale,height=o.c.dy*scale;
   const ratio=peak?Math.abs(o.v)/peak:0;
   const fill=o.v==null?'#a7b0b7':'hsl('+(o.v<0?210:22)+' 78% '+(97-58*ratio)+'%)';
   const title='L'+(o.i+1)+' · '+(o.v==null?'Pendiente':fmt(o.v,4)+' '+unit);
   const rect=shape('rect',{x,y,width,height,fill,tabindex:0,role:'button','data-id':o.i,'aria-label':title});
   rect.onclick=rect.onfocus=()=>inspect(o);
   if(width>19&&height>14)shape('text',{x:x+width/2,y:y+height/2+4,'text-anchor':'middle',fill:ratio>.75?'white':'#102c40','pointer-events':'none','font-size':Math.min(12,width/(1.5+String(o.i+1).length)*1.45)}).textContent='L'+(o.i+1);
  }
  if(m.bearings){
   const ids=new Set(m.bearings.faces.flatMap(f=>f.cells));
   for(const o of cells)if(ids.has(o.i))shape('rect',{x:cx+scale*o.x,y:cy-scale*(o.y+o.c.dy),width:o.c.dx*scale,height:o.c.dy*scale,fill:'#179858','fill-opacity':0.35,stroke:'#007b50','stroke-width':0.5,'pointer-events':'none'});
  }
  let local=[];
  if(ref && $('refZone').value!==''){
   const z=ref.zones[+$('refZone').value],[a,b,c,d]=z.bounds;
   local=cells.filter(o=>o.c.name===z.name && o.x<b-1e-9 && o.x+o.c.dx>a+1e-9 && o.y<d-1e-9 && o.y+o.c.dy>c+1e-9);
   if(local.length)shape('rect',{x:cx+scale*a,y:cy-scale*d,width:scale*(b-a),height:scale*(d-c),fill:'none',stroke:'#5920ac','stroke-width':3,'pointer-events':'none'});
  }
  inspect(cells.find(o=>o.i===selected)||local[0]||cells.find(o=>o.v!=null&&Math.abs(o.v)===peak)||cells[0]);
 }
 for(const id of ['plateZ','plateField','plateLoad','plateSource'])$(id).onchange=()=>{
  if(ref && id==='plateZ'){
   $('refZone').value=String(ref.zones.findIndex(z=>m.shells.some(c=>c.name===z.name&&layer(c)===$('plateZ').value)));
   if($('refZone').value!==''){zoneView();return}
  }
  selected=null;plot()
 };
 if(ref)$('refWorst').click();else plot();
}
if(m.comparison?.matrix){
 const study=m.comparison, {sources,limits,stats,matrix}=study;
 $('compare').hidden=$('reviewFilters').hidden=false;
 $('summary').textContent=study.summary.join(' · ');
 const number=v=>v==null?'—':v!==0&&Math.abs(v)<1e-6?v.toExponential(3):v.toLocaleString('es-EC',{maximumSignificantDigits:7});
 if(study.seismic?.length){
  $('lateral').hidden=false;
  const pairs=study.seismic;
  const select=$('lateralPair'), load=$('lateralCase');
  pairs.forEach(({pair:[i,j]},k)=>opt('lateralPair',k,sources[i]+' → '+sources[j]));
  select.value=String(Math.max(0,pairs.findIndex(p=>p.groups.some(g=>g.outside))));
  function response(){
   const {pair:[i,j],groups}=pairs[+select.value];
   const {notes,rows}=groups[+load.value], box=$('lateralNotes');
   box.replaceChildren();
   if(notes.length)el('strong',box,'Posibles causas y comprobaciones');
   notes.forEach(note=>el('p',box,note));
   const body=table('lateralRows',['Estado','Magnitud','Unidad',sources[i],sources[j],'Δ B−A','Margen','MAC o subespacio'],
     rows.map(r=>[r.state,r.label,r.unit,...[r.a,r.b,r.delta,r.limit,r.mac].map(number)]));
   Array.from(body.rows).forEach((tr,k)=>tr.dataset.status=rows[k].state);
  }
  select.onchange=()=>{
   const groups=pairs[+select.value].groups;
   load.replaceChildren();
   groups.forEach((g,k)=>opt('lateralCase',k,g.case+' · '+g.outside+' fuera · '+g.missing+' pendientes'));
   load.value=String(Math.max(0,groups.findIndex(g=>g.outside)));
   response();
  };
  load.onchange=response;
  select.onchange();
 }
 $('margin').textContent='Tolerancia de revisión = '+number(limits.percent)+' % del mayor valor absoluto + margen según unidad ('+
  Object.keys(limits).filter(u=>!['mac','percent','pp'].includes(u)).map(u=>number(limits[u])+' '+u).join(', ')+').'+(limits.pp!=null?' Masa · '+number(limits.pp)+' puntos porcentuales sin porcentaje adicional.':'');
 stats.forEach(({pair:[i,j]},k)=>opt('pair',k,sources[i]+' → '+sources[j]));
 for(const c of new Set(matrix.map(row=>row[0])))opt('load',c,c);
 for(const c of Object.keys(m.designFactors))opt('load',c,'Diseño · '+c);
 for(const [kind,label] of Object.entries({shell:'Muros y losas · lámina',displacement:'Desplazamientos',reaction:'Reacciones',drift:'Derivas',section:'Esfuerzos',period:'Períodos XY',slab:'Losas · membrana',wall:'Muros · membrana'}))opt('kind',kind,label);
 let page=0, rows=[], pair;
 const size=100;
 function display(){
  const start=page*size, shown=rows.slice(start,start+size);
  $('prevDiff').disabled=!page;
  $('nextDiff').disabled=start+size>=rows.length;
  $('rangeDiff').textContent=rows.length?(start+1)+'–'+(start+shown.length)+' de '+rows.length+' · por prioridad de revisión':'Sin registros para estos filtros';
  const body=table('diff',['Estado','Elemento','Caso','x/L','Componente','Unidad',...sources,'Δ B−A','Tolerancia'],
   shown.map(({row:[load,kind,name,id,x,field,unit,values],status,diff,limit})=>
    [status,name,load,number(x),field,unit,...values.map(number),number(diff),number(limit)]));
  Array.from(body.rows).forEach((tr,k)=>{
   const {row:[load,kind,name,id],status}=shown[k];
   tr.dataset.status=status;
   if(kind!=='section')return;
   const cell=tr.cells[1];cell.replaceChildren();
   el('button',cell,name).onclick=()=>{
    if(Object.hasOwn(r.cases,load))$('case').value=load;
    choose(bars.findIndex(b=>b.id===id));$('diagram').scrollIntoView({block:'center'});
   };
  });
 }
 function filter(){
  page=0;rows=[];pair=stats[+$('pair').value].pair;
  const [i,j]=pair;
  const label=$('load').value,design=Object.hasOwn(m.designFactors,label);
  $('formula').textContent=design?'Diseño · '+label+'  =  '+Object.entries(m.designFactors[label]).map(([c,k],i)=>(k<0?'− ':i?'+ ':'')+Math.abs(k)+' '+c).join(' '):'';
  if(m.shells?.length&&label&&label!=='Modal XY'&&Array.from($('plateLoad').options).some(o=>o.value===label)){
   $('plateLoad').value=label;$('plateLoad').onchange();
  }
  for(const row of design?designRows(label):matrix){
   const [load,kind,name,id,x,field,unit,values]=row;
   if(($('load').value&&$('load').value!==load)||($('kind').value&&$('kind').value!==kind))continue;
   const a=values[i],b=values[j],missing=a==null||b==null;
   const diff=missing?null:b-a,limit=missing?null:limits[unit]+limits.percent/100*Math.max(Math.abs(a),Math.abs(b));
   const status=missing?'Pendiente':Math.abs(diff)>limit?'Revisar':'Dentro';
   if($('status').value&&$('status').value!==status)continue;
   const score=missing?1:limit?Math.abs(diff)/limit:diff?Infinity:0;
   rows.push({row,status,diff,limit,score});
  }
  rows.sort((a,b)=>b.score-a.score);
  display();
 }
 for(const key of ['pair','load','kind','status'])$(key).onchange=filter;
 $('prevDiff').onclick=()=>{page--;display()};
 $('nextDiff').onclick=()=>{page++;display()};
 filter();
}
if(m.comparison?.rows){$('compare').hidden=false;$('summary').textContent=m.comparison.summary.join(' · ');table('diff',['Nudo','Caso','Componente','Unidad','Lumora','Externo','Diferencia'],m.comparison.rows.slice().sort((a,b)=>Math.abs(b.difference)-Math.abs(a.difference)).map(v=>['N'+(1+nodes.findIndex(n=>n.id===v.id)),v.case,v.field,v.unit,fmt(v.local,6),fmt(v.external,6),fmt(v.difference,6)]))}
$('member').onchange=()=>choose(+$('member').value);$('floor').onchange=()=>{const i=bars.findIndex(b=>b.axis!==2&&b.start[2]===+$('floor').value);if(i>=0)choose(i);else draw()};$('case').onchange=actions;
if(bars.length)choose(Math.max(0,bars.findIndex(b=>b.area>0)));
else{$('member').closest('section').hidden=true;draw();actions()}
</script></html>"""
