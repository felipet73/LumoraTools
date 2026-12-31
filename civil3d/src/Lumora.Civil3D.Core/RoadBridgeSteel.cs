using static System.Math;
namespace Lumora.Civil3D;

public sealed partial class RoadProject
{
    public List<(Point3[] Corners,double Depth)> DeckPanels {get;}=[];
    // Local frames use x across a cage, y along the beam, z through the thickness.
    private void BridgeSteel(BridgeLayout row,BridgeStructure a,double deck,double depth,
        Func<double,double,double,Point3> world,Func<double,Func<double,double,double,Point3>> seat)
    {
        double c=a.cover/1000,w=row.Sub!.width,l=row.Span+.30;
        static IEnumerable<double> Steps(double x,double y,double n)
        {
            for(int i=0;i<=n;i++)yield return x+(y-x)*i/n;
        }
        int panels=(int)(row.ShellSpec?["panels"]??1);
        void Strip(double x,double start,double end,double top,double width,double height,int steps)
        {
            double y=start;
            for(int i=1;i<=steps;i++)
            {
                double t=start+(end-start)*i/steps;
                DeckPanels.Add(([world(x-width/2,y,top),world(x+width/2,y,top),
                    world(x+width/2,t,top),world(x-width/2,t,top)],height));
                y=t;
            }
        }
        void Axis(string label,BarSet s,params Point3[] pts)
            =>Guides.Add(($"Armado · {label} · {s.count} Ø{s.bar} · estribo {s.links} mm · D/C {s.ratio:0.###}",pts));

        void Mat(string label,BarSet s,double b,double length,double h,Func<double,double,double,Point3> p,int steps=1)
        {
            if(s.count==0)return;
            double db=s.bar/1000d,e=c+db/2;
            foreach(var (z,sign) in new[]{(e,1),(h-e,-1)})
            {
                foreach(double y in Steps(e,length-e,Ceiling(length*s.count)))Axis(label,s,p(c,y,z),p(b-c,y,z));
                foreach(double x in Steps(e,b-e,Ceiling(b*s.count)))
                    Axis(label,s,Steps(c,length-c,steps).Select(t=>p(x,t,z+sign*db)).ToArray());
            }
        }

        void Beam(string label,BarSet s,double b,double length,double h,Func<double,double,double,Point3> p,int steps=1)
        {
            if(s.count==0)return;
            double e=c+.01+s.bar/2000d;
            foreach(double x in Steps(e,b-e,s.count-1))
            foreach(double z in new[]{e,h-e})Axis(label,s,Steps(c,length-c,steps).Select(t=>p(x,t,z)).ToArray());
            e=c+.005;
            if(s.links>0 && length>2*e)
            foreach(double y in Steps(e,length-e,Ceiling(1000*(length-2*e)/s.links)))
                Axis(label,s,p(e,y,e),p(b-e,y,e),p(b-e,y,h-e),p(e,y,h-e),p(e,y,e));
        }

        if(row.Shell?.contact is {} contact && row.ShellSpec is {} spec)
        {
            void Outline(string tag,double x,double y,double z,double length,double width,double skew)
            {
                Point3 P(int i,int j)=>world(y+width*j/2,x+length*i/2-skew*(y+width*j/2),z);
                Guides.Add((tag,[P(-1,-1),P(1,-1),P(1,1),P(-1,1),P(-1,-1)]));
            }
            for(int i=0;i<contact.pads.Length;i++){
                var pad=contact.pads[i];
                string label=contact.nonlinear is {} review?$" · placa {i+1} · sin contacto {review.loss[i]:P1}":"";
                Outline($"MEF · Apoyo {pad[0]+1} · {pad[3]:0.#} a {pad[4]:0.#} kPa"+label,pad[1],pad[2],deck-depth,spec["padL"],spec["padW"],0);
            }
            double k=Tan(spec["skew"]*PI/180);
            foreach(var stations in contact.x)foreach(var tire in contact.tracks)
                if(Abs(tire[1]*k)+(spec["wheelL"]+Abs(k)*spec["wheelW"])/2<=(stations[^1]-stations[0])/2)
                    Outline("MEF · Huella de referencia",(stations[0]+stations[^1])/2,tire[1],deck+.01,spec["wheelL"],spec["wheelW"],k);
            if(row.Shell.review is {} life)
            {
                var step=life.steps[^1];
                HydraulicResults.Add($"Resistencia D/C {life.peak:0.000} · camión de fatiga {step.cases} casos · variación D {step.change:P2} · {(life.within?"dentro de hipótesis":"revisar")} · requiere contraste externo.");
                if(life.ends is {} audit)
                {
                    var beam=audit.section;
                    HydraulicResults.Add($"Alma · EA {beam.ea:0.##} kN · EI {beam.ei:0.##} kN m² · GJ {beam.gj:0.##} kN m² · excentricidad {beam.offset:0.###} m");
                    foreach(var trial in audit.steps)
                        HydraulicResults.Add($"Extremos Q9 · {trial.divisions} · {trial.nodes} nudos · D máx. {trial.peaks.Max(v=>v[3]):0.#####} · cambio {trial.change:P2}");
                    if(audit.steps.LastOrDefault() is {} last)
                        for(int i=0;i<last.peaks.Length;i+=3)
                            HydraulicResults.Add($"Dominio {1+i/3} · Daño de losa al inicio {last.peaks[i+1][3]:0.#####} · al final {last.peaks[i+2][3]:0.#####}");
                    HydraulicResults.Add(audit.limited?"Extremos pendientes por límite de malla":
                        audit.stable?"Extremos estables en X · contrastar con OpenSees":"Revisar contacto y fatiga puntual en extremos");
                    if(audit.transverse is {} faces)
                    {
                        foreach(var y in faces.steps)
                            HydraulicResults.Add($"Caras · {y.nodes} nudos · D {y.peaks.Max(v=>v[3]):0.#####} · cambio {y.change:P2} · presión local {y.pressure!.Min(v=>v[4]):0.##} a {y.pressure!.Max(v=>v[5]):0.##} kPa");
                        if(faces.steps.LastOrDefault()?.pressure is {} pads)
                            for(int i=0;i<pads.Length;i++)
                            {
                                var pad=pads[i];
                                HydraulicResults.Add($"Placa {i+1} · X {pad[0]:0.###} · Y {pad[1]:0.###} m · camión · media {pad[2]:0.##} a {pad[3]:0.##} · local {pad[4]:0.##} a {pad[5]:0.##} · rango {pad[6]:0.##} kPa");
                            }
                        HydraulicResults.Add(faces.limited?"Caras pendientes por límite de malla":
                            faces.stable?"Estable en Y · contrastar cada placa con OpenSees":"Revisar presión y fatiga transversal");
                    }
                }
                if(life.transfer is {} tx)
                    HydraulicResults.Add($"Transferencia por el alma · {tx.cuts.Length} cortes · malla {tx.spatial:P2} · camión {tx.sweep:P2} · D de losa en cortes {tx.cuts.Max(q=>q[8]):0.#####} · "+
                        (tx.balanced && Max(tx.spatial,tx.sweep)<=spec["tol"]?"comparar con OpenSees":"revisar equilibrio o refinamiento"));
                for(int j=0;j<step.details.Length;j++)
                {
                    var part=step.details[j];var limit=life.strength[j];
                    HydraulicResults.Add($"{(j==0?"Losa":$"Vano {j}")} · M/Mr {limit.flexure:0.000} · V/Vr {limit.shear:0.000} · Δσ {part.stress:0.00} MPa · D {part.damage:0.0000} · vida S-N {(part.years>=120?"≥120":part.years.ToString("0.0"))} años");
                }
            }
            var final=contact.levels[^1];
            HydraulicResults.Add($"Lámina · {final.nodes} nudos · {final.elements} paneles · variación {final.error:P2} · presión media máxima {contact.pads.Max(t=>t[4]):0.#} kPa · "+
                (contact.converged?"convergencia numérica":contact.reason==2?"revisar límite de nudos":"revisar refinamiento"));
            if(contact.local is {} detail)
            {
                var end=detail.final;
                if(detail.target is {} focus)
                    HydraulicResults.Add($"Q9 · {(focus.span==0?"Todos los vanos":$"Vano {focus.span}")} · cortes sobre tolerancia {string.Join(" → ",focus.hot.Select(x=>x.Length))} · {focus.picks.SelectMany(x=>x).Distinct().Count()} cortes refinados");
                if(detail.target?.patch is int patchLevel)
                {
                    var mesh=contact.levels;
                    HydraulicResults.Add($"Submodelo Q9 · {mesh.Length-1-patchLevel} niveles · {mesh[patchLevel].nodes} → {mesh[^1].nodes} nudos · variación espacial {mesh[^1].error:P2}");
                    var check=contact.nonlinear!;
                    HydraulicResults.Add($"Barrido {check.steps[^1].changes.Max():P2} · contraste con ejes finales "+
                        (check.coupled.Length==2?string.Join(" / ",check.coupled.Select(x=>x.ToString("P2"))):"pendiente"));
                }
                if(end.cuts is {} cuts)
                {
                    for(int i=0;i<cuts.rows.Length;i++)
                    {
                        var v=cuts.rows[i];
                        string id=$"{i/5/a.girders+1}.{i/5%a.girders+1}.{i%5+1}";
                        string torsion=cuts.gauss==null?"":$" · T {v[6]:0.###} · ΔT {v[13]:0.###} kNm · Mxy {v[14]:0.###} · ΔMxy {v[15]:0.###} kNm/m";
                        if(row.Shell.review?.transfer is {} transfer)
                        {
                            var q=transfer.cuts[i];
                            torsion+=$" · camión ΔT {q[5]:0.###} kNm · ΔMxy {q[6]:0.###} kNm/m · D losa {q[8]:0.#####}";
                        }
                        if(detail.target is {} selection && (selection.span==0||selection.span==i/5/a.girders+1))
                            torsion+=$" · pasadas dirigidas {selection.picks.Count(row=>row.Contains(i))}"+(selection.hot[^1].Contains(i)?" · revisar":"");
                        if(detail.target is {patch:int startLevel} hierarchy && hierarchy.picks.Skip(startLevel-hierarchy.@base).Any(batch=>batch.Contains(i)))
                            torsion+=" · submodelo Q9";
                        Outline($"MEF · Corte {id} · {v[8]:0.###} MPa · Δ {v[9]:0.###} MPa"+torsion,(v[0]+v[1])/2,v[2],deck-a.slabDepth,v[1]-v[0],cuts.width,0);
                    }
                    HydraulicResults.Add($"Cortes · {cuts.rows.Length} de {cuts.length:0.###} × {cuts.width:0.###} m · tensión {cuts.rows.Max(v=>v[8]):0.###} MPa · rango {cuts.rows.Max(v=>v[9]):0.###} MPa");
                }
                HydraulicResults.Add($"Unión losa–viga · {end.masters} nudos independientes · residuo {end.equilibrium:E2} kNm · tensión {end.joints.Max(v=>v[0]):0.###} MPa · rango {end.joints.Max(v=>v[1]):0.###} MPa");
            }
            if(contact.nonlinear is {} reviewSteps){
                for(int j=1;j<reviewSteps.steps.Length;j++)
                {
                    var prev=reviewSteps.steps[j-1];
                    if(reviewSteps.steps[j].stations is not {} axes)continue;
                    for(int i=0;i<axes.Length;i++)
                    {
                        var line=axes[i];
                        var old=prev.stations?[i]??Enumerable.Range(0,prev.samples)
                            .Select(r=>line[0]+(line[^1]-line[0])*r/prev.samples).Append(line[^1]).ToArray();
                        foreach(double x in line.Except(old))
                        {
                            double lo=contact.y[0],hi=contact.y[^1];
                            if(k!=0){
                                double t=(x-contact.x[0][0])/k,u=(x-contact.x[^1][^1])/k;
                                lo=Max(lo,Min(t,u));hi=Min(hi,Max(t,u));
                            }
                            Guides.Add(($"MEF · Eje móvil {i+1} · {x:0.0000} m · barrido {j}",
                                [world(lo,x-k*lo,deck+.015),world(hi,x-k*hi,deck+.015)]));
                        }
                    }
                }
                var step=reviewSteps.steps[^1];
                HydraulicResults.Add($"Barrido · {step.cases} casos · variación {step.changes.Max():P2} · área sin apoyo {step.loss:P1} · residuo {step.residual:G3} kN · "+
                    (reviewSteps.sweepOK?"barrido estable":"revisar barrido"));
                if(contact.reason==4)HydraulicResults.Add("No se resolvió el equilibrio del contacto.");
                if(contact.reason==5)HydraulicResults.Add("La malla cambió al densificar el barrido.");
            }
            if(!contact.compression)HydraulicResults.Add("Revisar posible levantamiento en los apoyos.");
        }
        int segments=row.Shell==null?1:panels*a.beams.Length;
        if(row.Shell!=null)Strip(0,-l/2,l/2,deck,w,a.slabDepth,segments);
        Mat("Losa",a.slab,w,l,a.slabDepth,(x,y,z)=>world(x-w/2,y-l/2,deck-a.slabDepth+z),segments);
        double start=-l/2;
        for(int i=0;i<a.beams.Length;i++)
        {
            var b=a.beams[i];
            if(row.Spatial is {} sp)
            {
                int m=sp.transverse[i].panels;
                double at=start+(i==0?.15:0),z=deck-(depth+a.slabDepth)/2;
                string label=$"MEF · Vano {i+1} · torsión {sp.transverse[i].torque:0.##} kNm";
                for(int g=0;g<a.girders;g++)
                {
                    double x=w*((g+.5)/a.girders-.5);
                    Guides.Add((label,Steps(at,at+b.length,panels).Select(t=>world(x,t,z)).ToArray()));
                }
                if(row.Shell is {} sh)
                {
                    string tag=$"MEF · Lámina {i+1} · M− {sh.girders[i].negative:0.##} kNm · D {sh.fatigue[i].damage:0.###}";
                    double mid=deck-a.slabDepth/2;
                    var stations=sh.contact?.x[i]??Steps(at,at+b.length,panels).ToArray();
                    if(sh.contact!=null)tag+=sh.contact.converged?" · convergente":" · revisar malla";
                    if(sh.contact?.local is {} local)
                    {
                        int stride=(stations.Length-1)*UnitCell;
                        var values=local.final.joints.Skip(i*a.girders).Take(a.girders).ToArray();
                        tag+=$" · σ {values.Max(v=>v[0]):0.###} MPa · Δσ {values.Max(v=>v[1]):0.###} MPa";
                        if(local.final.cuts?.gauss is {} peaks)
                        {
                            var g=peaks[i];
                            tag+=" · Q9";
                            HydraulicResults.Add($"Vano {i+1} · Q9 · Gauss 3×3 · Mxy {g[2]:0.###} · ΔMxy {g[4]:0.###} kNm/m · T {g[3]:0.###} · ΔT {g[5]:0.###} kNm");
                        }
                        foreach(var cell in local.cells.Where(v=>v[0]/stride==i))
                        {
                            var tile=new Tile(cell[0]%stride,cell[1],cell[2]);
                            if(local.final.cuts?.gauss!=null)
                            {
                                var points=tile.Points(2).Select(p=>world(AtCell(sh.contact.y,p.y,2),AtCell(stations,p.x,2),mid)).ToArray();
                                Guides.Add((tag,[points[0],points[1],points[2],points[5],points[8],points[7],points[6],points[3],points[0]]));
                                Guides.Add((tag,[points[1],points[4],points[7]]));
                                Guides.Add((tag,[points[3],points[4],points[5]]));
                                continue;
                            }
                            var corners=tile.Corners();
                            Guides.Add((tag,corners.Append(corners[0]).Select(p=>world(AtCell(sh.contact.y,p.y),AtCell(stations,p.x),mid)).ToArray()));
                        }
                    }
                    else
                    {
                    foreach(double t in stations)
                        Guides.Add((tag,[world(-w/2,t,mid),world(w/2,t,mid)]));
                    foreach(double x in sh.contact?.y??new[]{-w/2,w/2}.Concat(Enumerable.Range(0,a.girders).Select(g=>w*((g+.5)/a.girders-.5))))
                        Guides.Add((tag,stations.Select(t=>world(x,t,mid)).ToArray()));
                    }
                }
                for(int j=0;j<=m;j++)
                {
                    double y=at+b.length*j/m,edge=w*(.5-.5/a.girders);
                    Guides.Add((label,[world(-edge,y,z),world(edge,y,z)]));
                }
            }
            double length=b.length+(i==0?.15:0)+(i==a.beams.Length-1?.15:0);
            HydraulicResults.Add($"Vano {i+1} · {b.length:0.##} m · M {b.steel.moment:0.#} kNm · V {b.steel.shear:0.#} kN · {b.steel.count} Ø{b.steel.bar} por cara · flecha {b.deflection:0.##} mm");
            for(int k=0;k<a.girders;k++)
            {
                double x0=w*((k+.5)/a.girders-.5),y0=start+length/2,z0=deck-(depth+a.slabDepth)/2;
                if(row.Shell!=null)Strip(x0,start,start+length,deck-a.slabDepth,a.web,depth-a.slabDepth,panels);
                else BridgeBodies.Add(new(world(x0,y0,z0),world(x0+1,y0,z0),a.web,length,depth-a.slabDepth,false,9));
                Beam($"Viga {i+1}.{k+1}",b.steel,a.web,length,depth-a.slabDepth,
                    (x,y,z)=>world(x0+x-a.web/2,start+y,deck-depth+z),panels);
            }
            start+=length;
        }
        for(int i=0;i<a.actions.Length;i++)
        {
            var action=a.actions[i];var v=row.Sub.supports[i];var s=action.steel;
            double d=v.stem,t=v.at,h=v.height-a.head;
            world=seat(t);
            if(v.side!=0)
            {
                Mat(v.side<0?"Estribo A":"Estribo B",s,v.height,w,d,(x,y,z)=>world(y-w/2,t+z-d/2,v.top+x));
                continue;
            }
            if(v.height<=a.head+.15)continue;
            double z0=deck-depth-a.head/2;
            BridgeBodies.Add(new(world(0,t,z0),world(1,t,z0),w,d,a.head,false,9));
            Beam($"Cabezal {i}",action.header!,d,w,a.head,(x,y,z)=>world(y-w/2,t+x-d/2,deck-depth-a.head+z));
            if(s.count==0 || h<=2*c+.01)continue;
            string label=$"Pila {i}";
            double radius=d/2-c-.01-s.bar/2000d;
            for(int k=0;k<s.count;k++)
            {
                double angle=2*PI*k/s.count,x=radius*Cos(angle),y=t+radius*Sin(angle);
                Axis(label,s,world(x,y,v.top+c),world(x,y,v.top+h-c));
            }
            radius=d/2-c-.005;
            if(s.links>0)
            foreach(double z in Steps(c+.005,h-c-.005,Ceiling(1000*(h-2*c-.01)/s.links)))
                Axis(label,s,Enumerable.Range(0,33).Select(k=>world(radius*Cos(k*PI/16),t+radius*Sin(k*PI/16),v.top+z)).ToArray());
        }
    }
}

