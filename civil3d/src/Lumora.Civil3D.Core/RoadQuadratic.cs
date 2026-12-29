using static System.Math;
using Inputs=System.Collections.Generic.Dictionary<string,double>;

namespace Lumora.Civil3D;
public sealed partial class RoadProject
{
    private static double[] Basis9(double t)=>[1-3*t+2*t*t,4*t*(1-t),t*(2*t-1)];
    private static double[] Average9(double a,double b)
    {
        var v=Basis9((a+b)/2);
        double d=(b-a)*(b-a)/12;
        return [v[0]+2*d,v[1]-4*d,v[2]+2*d];
    }
    private static IEnumerable<(double t,double w)> Rule9(double a,double b)
    {
        double h=b-a;
        yield return(a+h*((1-Sqrt(.6))/2),h*5/18);
        yield return(a+.5*h,h*4/9);
        yield return(a+h*((1+Sqrt(.6))/2),h*5/18);
    }
    // Tensor product numbering (x index first). All coordinates are in [0,1].
    private static (double[] n,double[,] d,double[,] jac) Shape9(double x,double y,double[,] xy)
    {
        var a=Basis9(x);var b=Basis9(y);
        double[] dx=[4*x-3,4-8*x,4*x-1],dy=[4*y-3,4-8*y,4*y-1];
        var d=new double[2,9];var n=new double[9];
        for(int i=0;i<9;i++)
        {
            n[i]=a[i/3]*b[i%3];
            d[0,i]=dx[i/3]*b[i%3];d[1,i]=a[i/3]*dy[i%3];
        }
        return(n,d,ShellProduct(d,xy));
    }
    internal record struct SectionPatch(double x,double z,double y,double v,double slope,double area,double length,double width,double offset);

    internal static (double[,] k,double[,] result) ShellPanel9(double[,] xy,double e,double h,List<SectionPatch> patches)
    {
        double[,] c={{1,.2,0},{.2,1,0},{0,0,.4}},dmat=new double[3,3];
        for(int i=0;i<3;i++)for(int j=0;j<3;j++){c[i,j]*=e/.96;dmat[i,j]=c[i,j]*h*h*h/12;}
        var k=new double[45,45];
        // First 54 rows are signed point responses. Each clipped window adds
        // six integrated rows, never a combination of pointwise envelopes.
        var result=new double[54+6*patches.Count,45];
        void Sample(double x,double y,double weight,int start,bool stiffness)
        {
            var (_,d,jac)=Shape9(x,y,xy);
            double det=jac[0,0]*jac[1,1]-jac[1,0]*jac[0,1];
            Check(det>1e-9);
            double[,] inv={{jac[1,1]/det,-jac[0,1]/det},{-jac[1,0]/det,jac[0,0]/det}};
            var grad=ShellProduct(inv,d);
            for(int m=0;m<2;m++)
            {
                var b=new double[3,45];
                for(int i=0;i<9;i++)
                {
                    int t=5*i+(m==0?3:0);
                    b[0,t]=b[2,t+1]=grad[0,i];b[1,t+1]=b[2,t]=grad[1,i];
                }
                var stress=ShellProduct(m==0?dmat:c,b);
                double scale=m==0?1:h;
                if(stiffness)AddEnergy(k,b,stress,weight*det*scale);
                for(int i=0;i<3;i++)for(int j=0;j<45;j++)
                    result[start+3*m+i,j]+=(stiffness?1:weight)*scale*stress[i,j];
            }
            if(!stiffness)return;
            var shear=new double[2,45];
            // Project covariant shear linearly along its derivative direction.
            for(int r=0;r<2;r++)
            for(int sign=-1;sign<=1;sign+=2)
            {
                double q=(1+sign/Sqrt(3))/2,w=.5+sign*Sqrt(3)*((r==0?x:y)-.5);
                var (n,ds,tangent)=Shape9(r==0?q:x,r==1?q:y,xy);
                for(int i=0;i<9;i++)
                {
                    shear[r,i*5+2]+=w*ds[r,i];
                    shear[r,i*5+3]-=w*n[i]*tangent[r,0];
                    shear[r,i*5+4]-=w*n[i]*tangent[r,1];
                }
            }
            shear=ShellProduct(inv,shear);
            AddEnergy(k,shear,shear,5*e*h*det*weight/14.4);
        }
        int row=0;
        foreach(var (x,wx) in Rule9(0,1))foreach(var (y,wy) in Rule9(0,1))
        {
            Sample(x,y,wx*wy,row,true);row+=6;
        }
        foreach(var p in patches)
        {
            foreach(var (x,wx) in Rule9(p.x,p.z))foreach(var (y,wy) in Rule9(p.y,p.v))
                Sample(x,y,wx*wy*p.length*p.width*(1-p.slope*(p.offset+p.width*y))/p.area,row,false);
            row+=6;
        }
        return (k,result);
    }

    private sealed partial class LocalMesh
    {
        private readonly int order;
        private readonly List<List<SectionPatch>> regions=new();
        private double[][]? gauss;
        private int[] panelSpans=[];
        private static double[] Nodal(double[] a,double[] b,double[,] t)
        {
            var values=new double[t.GetLength(1)];
            for(int i=0;i<9;i++)for(int j=0;j<values.Length;j++)
                values[j]+=a[i/3]*b[i%3]*t[i,j];
            return values;
        }
        public void RecordTwist(int id,ShellBounds value)
        {
            if(gauss==null)return;
            var g=gauss[panelSpans[id]];
            g[2]=Max(g[2],value.Peak);g[4]=Max(g[4],value.range);
        }
        private static void Tire9(Dictionary<int,double> loads,double[] xs,double[] ys,int[] nodes,double[,] t,
            double at,double y,Inputs s,double k)
        {
            double l=s["wheelL"],w=s["wheelW"],a=xs[0],dx=xs[1]-a,b=ys[0],dy=ys[1]-b;
            double lo=Max(b,y-w/2),hi=Min(ys[1],y+w/2);
            if(hi<=lo)return;
            var cuts=new List<double>{lo,hi};
            if(k!=0)foreach(double x in xs)foreach(double q in new[]{-l/2,l/2})
            {
                double z=(at+q-x)/k;
                if(z>lo && z<hi)cuts.Add(z);
            }
            cuts.Sort();
            for(int i=1;i<cuts.Count;i++)
            foreach(var (z,weight) in Rule9(cuts[i-1],cuts[i]))
            {
                double center=at-k*z,x1=Max(a,center-l/2),x2=Min(xs[1],center+l/2);
                if(x2<=x1)continue;
                var values=Nodal(Average9((x1-a)/dx,(x2-a)/dx),Basis9((z-b)/dy),t);
                for(int j=0;j<nodes.Length;j++)
                {
                    int id=nodes[j]*5+2;
                    loads[id]=loads.GetValueOrDefault(id)+weight*(x2-x1)*values[j]/(l*w);
                }
            }
        }
    }
}
