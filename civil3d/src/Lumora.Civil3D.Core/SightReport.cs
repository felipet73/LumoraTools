using System.Globalization;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace Lumora.Civil3D;

public record SightRay(double Station, double Target, Point3 Eye, Point3 End, Point3? Hit,
    string? Obstacle, bool Partial, bool Covered);

public record SightReport(long Handle, string Region, int Revision, double Lane,
    (double Station, double Base)[] Profile, SightRay[] Rays)
{
    static void Check(bool valid)
    {
        if (!valid) throw new InvalidDataException("Recalcula las visuales con el corredor, terreno y obstáculos actuales.");
    }

    static double Number(JsonElement source, string key)
    {
        var x = source.GetProperty(key).GetDouble();
        Check(double.IsFinite(x));
        return x;
    }

    static double[] Vector(JsonElement e, int count)
    {
        var values = e.EnumerateArray().Select(x=>x.GetDouble()).ToArray();
        Check(values.Length==count && values.All(double.IsFinite));
        return values;
    }

    public static SightReport Parse(JsonElement root, Guid drawing, bool requireClear = false)
    {
        var corridor = root.GetProperty("corridor").GetString() ?? "";
        var region = root.GetProperty("region").GetString() ?? "";
        int revision = root.GetProperty("revision").GetInt32();
        Check(root.GetProperty("schema").GetString()=="Lumora.Mass.1" && drawing!=Guid.Empty &&
            root.GetProperty("drawing").GetGuid()==drawing && revision>0 &&
            Regex.IsMatch(corridor,@"^CORRIDOR/[0-9A-Fa-f]{1,15}\z") &&
            Regex.IsMatch(region,@"^[0-9]{1,6}/[0-9]{1,6}\z"));
        var handle = long.Parse(corridor[9..], NumberStyles.HexNumber, CultureInfo.InvariantCulture);
        var config = root.GetProperty("config").GetProperty("grade").GetProperty("nevi").GetProperty("sight");
        var grade = root.GetProperty("grade");
        var report = grade.GetProperty("nevi");
        var sight = report.GetProperty("sight");
        var origin = Vector(sight.GetProperty("origin"),3);
        var axis = Vector(sight.GetProperty("axis"),2);
        double lane=Number(config,"lane"), step=Number(config,"spacing"), distance=Number(report,"required");
        Check(Math.Abs(axis[0]*axis[0]+axis[1]*axis[1]-1)<1e-7 && lane is >=0 and <=20 &&
            step is >=.5 and <=20 && distance>0 && Number(config,"eye") is >=.5 and <=4 &&
            Number(config,"target") is >=.05 and <=3);
        Point3 World(JsonElement e)
        {
            var v=Vector(e,3);
            Check(v.All(x=>Math.Abs(x)<=101000));
            return new(origin[0]+axis[0]*v[0]-axis[1]*v[1],
                       origin[1]+axis[1]*v[0]+axis[0]*v[1],origin[2]+v[2]);
        }
        var profile=grade.GetProperty("profile").EnumerateArray()
            .Select(p=>(Station:Number(p,"pk"),Base:Number(p,"base"))).ToArray();
        Check(profile.Length is >=3 and <=101);
        for (int j=1;j<profile.Length;j++) Check(profile[j].Station>profile[j-1].Station);
        double first=profile[0].Station, last=profile[^1].Station, length=last-first;
        int n=(int)Math.Ceiling(length/step);
        var source=sight.GetProperty("rays");
        Check(n is >=1 and <=400 && source.GetArrayLength()==2*n);
        List<SightRay> rays=[];
        foreach (var e in source.EnumerateArray())
        {
            int sign=rays.Count<n ? 1 : -1;
            double pk=(sign==1?first:last)+sign*length*(rays.Count%n)/n;
            double to=Math.Clamp(pk+sign*distance,first,last);
            bool partial=Math.Abs(pk-to)<distance-1e-6, covered=e.GetProperty("covered").GetBoolean();
            Check(Math.Abs(pk-Number(e,"pk"))<1e-6 && Math.Abs(to-Number(e,"to"))<1e-6 &&
                partial==e.GetProperty("partial").GetBoolean());
            var a=World(e.GetProperty("a"));
            var b=World(e.GetProperty("b"));
            Point3? hit=e.TryGetProperty("hit",out var point) ? World(point) : null;
            var obstacle=e.TryGetProperty("obstacle",out var name) ? name.GetString() : null;
            Check(hit.HasValue==!string.IsNullOrWhiteSpace(obstacle));
            rays.Add(new(pk,to,a,b,hit,obstacle,partial,covered));
        }
        int blocked=rays.Count(r=>r.Hit.HasValue), missing=rays.Count(r=>!r.Covered);
        Check(blocked==Number(sight,"blocked") && missing==Number(sight,"missing") &&
            rays.Count(r=>r.Partial)==Number(sight,"partial"));
        if (requireClear) Check(blocked==0 && missing==0 && rays.Any(r=>!r.Partial));
        return new(handle,region,revision,lane,profile,rays.ToArray());
    }

    public void VerifySections(IReadOnlyList<CrossSection> sections, double unit)
    {
        var current=sections.Where(x=>x.Region==Region).ToArray();
        Check(current.Length==Profile.Length && unit>0);
        for (int i=0;i<current.Length;i++)
        {
            var section=current[i];
            Check(section.Station is double pk && Math.Abs(pk*unit-Profile[i].Station)<1e-5);
            Point3 At(double offset)
            {
                for (int j=1;j<section.Top.Count;j++)
                {
                    var a=section.Top[j-1];
                    var b=section.Top[j];
                    if (a.Offset*unit>offset || b.Offset*unit<offset || a.Offset>=b.Offset) continue;
                    double f=(offset/unit-a.Offset)/(b.Offset-a.Offset);
                    double Mix(double x,double y) => (x+(y-x)*f)*unit;
                    return new(Mix(a.XYZ.X,b.XYZ.X),Mix(a.XYZ.Y,b.XYZ.Y),Mix(a.XYZ.Z,b.XYZ.Z));
                }
                throw new InvalidDataException("Carril fuera de la calzada.");
            }
            Check(Math.Abs(At(0).Z-Profile[i].Base)<.001);
            if (i!=0 && i!=current.Length-1) continue;
            var expected=At(i==0 ? Lane : -Lane);
            var eye=Rays[i==0 ? 0 : Rays.Length/2].Eye;
            Check(Math.Abs(expected.X-eye.X)<.002 && Math.Abs(expected.Y-eye.Y)<.002);
        }
    }
}
