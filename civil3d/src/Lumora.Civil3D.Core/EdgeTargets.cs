using System.Text.RegularExpressions;

namespace Lumora.Civil3D;

// Select explicit lane edges only. Surface, daylight and utility targets must survive unchanged.
public static class EdgeTargets
{
    public record Selection(object Target, bool Left, bool Offset, string Name);

    public static IReadOnlyList<Selection> Select(IEnumerable<object> targets, bool widths)
    {
        var found=new List<Selection>();
        foreach (var t in targets)
        {
            string Read(string key)=>CivilGeometry.Property(t,key)?.ToString()??"";
            var type=Read("TargetType");
            bool offset=type=="Offset";
            if (offset ? !widths : type is not ("Elevation" or "Profile")) continue;
            string name=string.Join(" ",Read("SubassemblyName"),Read("DisplayName"),Read("LogicalName")).Trim();
            string token=Regex.Replace(name,@"([a-z])([A-Z])","$1 $2").ToLowerInvariant();
            var words=Regex.Split(token,@"[^a-z0-9]+");
            if (!words.Any(x=>x is "lane" or "carril" or "edge" or "borde" or "lumora" or "lm")) continue;
            if (words.Any(x=>x is "shoulder" or "berma" or "daylight" or "ditch" or "cuneta" or "median")) continue;
            bool left=words.Any(x=>x is "left" or "izq" or "izquierda" or "izquierdo");
            bool right=words.Any(x=>x is "right" or "der" or "derecha" or "derecho");
            if (left==right) continue;
            found.Add(new(t,left,offset,name));
        }
        if (found.Count!=(widths?4:2) || found.GroupBy(x=>(x.Left,x.Offset)).Any(g=>g.Count()!=1))
            throw new InvalidOperationException("Se requieren objetivos únicos de elevación"+
                (widths?" y ancho":"")+" por carril. Usa Lumora Izq y Lumora Der en los nombres de los subensamblajes.");
        return found;
    }

    public static void Verify(IReadOnlyList<BankStation> edges, IEnumerable<CrossSection> result, double unit, double dz)
    {
        var list=result.ToArray();
        if (list.Length<2 || list.Any(s=>!s.Station.HasValue) ||
            Math.Abs(list.First().Station!.Value*unit-edges[0].Station)>.001 ||
            Math.Abs(list.Last().Station!.Value*unit-edges[^1].Station)>.001)
            throw new InvalidOperationException("La región reconstruida cambió de extensión.");
        int j=1;
        double last=double.NegativeInfinity;
        foreach(var s in list)
        {
            var pk=s.Station!.Value*unit;
            while(j+1<edges.Count && edges[j].Station<pk) j++;
            var a=edges[j-1]; var b=edges[j];
            double t=(pk-a.Station)/(b.Station-a.Station);
            bool Fits(double v,double x,double y)=>Math.Abs(v*unit-(x+(y-x)*t))<.01;
            if (pk<=last || s.Top.Count<2 ||
                !Fits(-s.Top[0].Offset,a.LeftWidth,b.LeftWidth) ||
                !Fits(s.Top[^1].Offset,a.RightWidth,b.RightWidth) ||
                !Fits(s.Top[0].XYZ.Z,a.Left+dz,b.Left+dz) ||
                !Fits(s.Top[^1].XYZ.Z,a.Right+dz,b.Right+dz))
                throw new InvalidOperationException($"Diferencia en los bordes al reconstruir el PK {pk:0.###}.");
            last=pk;
        }
    }
}
