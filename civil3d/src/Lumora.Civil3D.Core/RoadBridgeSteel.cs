using static System.Math;
namespace Lumora.Civil3D;

public sealed partial class RoadProject
{
    // Local frames use x across a cage, y along the beam, z through the thickness.
    private void BridgeSteel(BridgeLayout row,BridgeStructure a,double deck,double depth,
        Func<double,double,double,Point3> world)
    {
        double c=a.cover/1000,w=row.Sub!.width,l=row.Span+.30;
        static IEnumerable<double> Steps(double x,double y,double n)
        {
            for(int i=0;i<=n;i++)yield return x+(y-x)*i/n;
        }
        void Axis(string label,BarSet s,params Point3[] pts)
            =>Guides.Add(($"Armado · {label} · {s.count} Ø{s.bar} · estribo {s.links} mm · D/C {s.ratio:0.###}",pts));

        void Mat(string label,BarSet s,double b,double length,double h,Func<double,double,double,Point3> p)
        {
            if(s.count==0)return;
            double db=s.bar/1000d,e=c+db/2;
            foreach(var (z,sign) in new[]{(e,1),(h-e,-1)})
            {
                foreach(double y in Steps(e,length-e,Ceiling(length*s.count)))Axis(label,s,p(c,y,z),p(b-c,y,z));
                foreach(double x in Steps(e,b-e,Ceiling(b*s.count)))
                    Axis(label,s,p(x,c,z+sign*db),p(x,length-c,z+sign*db));
            }
        }

        void Beam(string label,BarSet s,double b,double length,double h,Func<double,double,double,Point3> p)
        {
            if(s.count==0)return;
            double e=c+.01+s.bar/2000d;
            foreach(double x in Steps(e,b-e,s.count-1))
            foreach(double z in new[]{e,h-e})Axis(label,s,p(x,c,z),p(x,length-c,z));
            e=c+.005;
            if(s.links>0 && length>2*e)
            foreach(double y in Steps(e,length-e,Ceiling(1000*(length-2*e)/s.links)))
                Axis(label,s,p(e,y,e),p(b-e,y,e),p(b-e,y,h-e),p(e,y,h-e),p(e,y,e));
        }

        Mat("Losa",a.slab,w,l,a.slabDepth,(x,y,z)=>world(x-w/2,y-l/2,deck-a.slabDepth+z));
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
                    Guides.Add((label,[world(x,at,z),world(x,at+b.length,z)]));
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
                BridgeBodies.Add(new(world(x0,y0,z0),world(x0+1,y0,z0),a.web,length,depth-a.slabDepth,false,9));
                Beam($"Viga {i+1}.{k+1}",b.steel,a.web,length,depth-a.slabDepth,
                    (x,y,z)=>world(x0+x-a.web/2,start+y,deck-depth+z));
            }
            start+=length;
        }
        for(int i=0;i<a.actions.Length;i++)
        {
            var action=a.actions[i];var v=row.Sub.supports[i];var s=action.steel;
            double d=v.stem,t=v.at,h=v.height-a.head;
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

