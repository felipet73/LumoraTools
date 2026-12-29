using static System.Math;
using Inputs = System.Collections.Generic.Dictionary<string,double>;

namespace Lumora.Civil3D;
public sealed partial class RoadProject
{
    internal sealed record ModeResult(double period,double x,double y);
    internal sealed record ModalNode(double force,double yaw,double drift);
    internal sealed record ModalReport(ModeResult[] modes,double massX,double massY,double baseX,double baseY,ModalNode[] nodes);

    // Symmetric Jacobi rotations on the mass-normalized in-plane system (at most 18 DOFs).
    private static double[,] Eigenvectors(double[,] k)
    {
        int n=k.GetLength(0);
        var v=new double[n,n];
        for(int i=0;i<n;i++)v[i,i]=1;
        for(int step=0;step<100*n*n;step++)
        {
            double largest=0;
            int p=0,q=1;
            for(int i=0;i<n;i++)for(int j=i+1;j<n;j++)
                if(Abs(k[i,j])>largest){largest=Abs(k[i,j]);p=i;q=j;}
            if(largest<1e-11)return v;
            double tau=(k[q,q]-k[p,p])/(2*k[p,q]);
            double t=(tau<0?-1:1)/(Abs(tau)+Sqrt(1+tau*tau)),c=1/Sqrt(1+t*t),s=t*c;
            k[p,p]-=t*k[p,q];k[q,q]+=t*k[p,q];k[p,q]=k[q,p]=0;
            for(int i=0;i<n;i++)
            {
                if(i!=p && i!=q)
                {
                    double x=k[i,p],y=k[i,q];
                    k[p,i]=k[i,p]=c*x-s*y;
                    k[q,i]=k[i,q]=s*x+c*y;
                }
                double a=v[i,p],b=v[i,q];
                v[i,p]=c*a-s*b;v[i,q]=s*a+c*b;
            }
        }
        throw new InvalidDataException("No convergen los modos del puente.");
    }

    internal static double Cqc(double[] omega,double damping,double[] values)
    {
        double total=0,z=damping*damping;
        for(int i=0;i<omega.Length;i++)for(int j=0;j<omega.Length;j++)
        {
            double r=omega[i]/omega[j];
            double rho=8*z*(1+r)*Pow(r,1.5)/(Pow(1-r*r,2)+4*z*r*Pow(1+r,2));
            total+=rho*values[i]*values[j];
        }
        return Sqrt(Max(0,total));
    }

    internal static ModalReport Modal(Inputs a,Inputs p,Inputs f,double h,double[] stations,
        BridgeSupport[] supports,QuakeResult quake)
    {
        int n=stations.Length,N=3*n;
        double w=f["width"],E=4700*Sqrt(a["fc"])*1000*a["cracked"];
        double area=w*a["slab"]+a["girders"]*a["web"]*(h-a["slab"]),pitch=w/a["girders"];
        double inertia=a["slab"]*Pow(w,3)/12;
        for(int i=0;i<a["girders"];i++)
            inertia+=a["web"]*(h-a["slab"])*(Pow(a["web"],2)/12+Pow(pitch*(i+.5)-w/2,2));
        var mass=new double[N];var K=new double[N,N];var springs=new List<double[,]>();
        for(int i=0;i<n;i++)
        {
            int j=i*3;
            var s=supports[i];var node=quake.nodes[i];
            double b=s.stem,H=s.height,iy=s.side!=0?b*Pow(w,3)/12:PI*Pow(b,4)/64;
            double group=s.count*f["efficiency"],kz=a["kv"]*group,lever=Pow(3*s.diameter,2)*(Pow(s.count/2d,2)-1)/12;
            double ky=1/(1/a["bearing"]+Pow(H,3)/(3*E*iy)+1/(a["kh"]*group)+Pow(H+s.capDepth,2)/(kz*lever));
            double kx=node.stiffness,offset=w*p["eccentric"];
            double[,] spring={{kx,0,-offset*kx},{0,ky,0},{-offset*kx,0,kx*(offset*offset+w*w/12)}};
            springs.Add(spring);Assemble(K,[j,j+1,j+2],spring);
            mass[j]=mass[j+1]=node.weight/9.81;
            mass[j+2]=mass[j]*w*w/12;
            if(i==0)continue;
            double length=stations[i]-stations[i-1],axial=E*area/length;
            Assemble(K,[j-3,j],new double[,]{{axial,-axial},{-axial,axial}});
            Assemble(K,[j-2,j-1,j+1,j+2],Bend(E*inertia,length));
        }
        for(int i=0;i<N;i++)for(int j=0;j<N;j++)K[i,j]/=Sqrt(mass[i]*mass[j]);
        var V=Eigenvectors(K);
        int count=Min(N,(int)p["modes"]);
        int[] order=Enumerable.Range(0,N).OrderBy(i=>K[i,i]).Take(count).ToArray();
        Check(K[order[0],order[0]]>0);
        double[] omega=order.Select(i=>Sqrt(K[i,i])).ToArray();
        double[] periods=omega.Select(x=>2*PI/x).ToArray();
        double[][] parts=[new double[count],new double[count]];
        var forces=new double[2,n];var yaw=new double[2,n];var drift=new double[2,n];var shear=new double[2];
        for(int axis=0;axis<2;axis++)
        {
            var disp=new double[count,N];var reac=new double[count,N];var bases=new double[count];
            for(int m=0;m<count;m++)
            {
                int col=order[m];double gamma=0,weight=0;
                for(int i=axis;i<N;i+=3){gamma+=Sqrt(mass[i])*V[i,col];weight+=mass[i];}
                parts[axis][m]=gamma*gamma/weight;
                double amplitude=gamma*9.81*a["sa"]*Min(1,a["corner"]/periods[m])/K[col,col];
                for(int i=0;i<N;i++)disp[m,i]=V[i,col]*amplitude/Sqrt(mass[i]);
                for(int i=0;i<n;i++)
                {
                    for(int j=0;j<3;j++)for(int k=0;k<3;k++)reac[m,3*i+j]+=springs[i][j,k]*disp[m,3*i+k];
                    bases[m]+=reac[m,3*i+axis];
                }
            }
            double Combine(double[,] result,int j)=>Cqc(omega,p["damping"],Enumerable.Range(0,count).Select(m=>result[m,j]).ToArray());
            shear[axis]=Cqc(omega,p["damping"],bases);
            for(int i=0;i<n;i++)
            {
                int j=3*i;
                forces[axis,i]=Sqrt(Pow(Combine(reac,j),2)+Pow(Combine(reac,j+1),2));
                yaw[axis,i]=Combine(reac,j+2);
                drift[axis,i]=Sqrt(Pow(Combine(disp,j),2)+Pow(Combine(disp,j+1),2))+w/2*Combine(disp,j+2);
            }
        }
        double Pair(double[,] x,int j)=>Max(x[0,j]+.3*x[1,j],x[1,j]+.3*x[0,j]);
        var nodes=Enumerable.Range(0,n).Select(i=>new ModalNode(Pair(forces,i),Pair(yaw,i),1000*Pair(drift,i))).ToArray();
        var modes=Enumerable.Range(0,count).Select(i=>new ModeResult(periods[i],parts[0][i],parts[1][i])).ToArray();
        return new(modes,parts[0].Sum(),parts[1].Sum(),shear[0],shear[1],nodes);
    }
}

