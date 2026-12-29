using System.Text.Json;
using System.Text.RegularExpressions;

namespace Lumora.Civil3D;

public record MassPoint(double Station, double Balance);
public record MassChart(string Region, long Handle, int Revision, string Fingerprint,
    List<MassPoint> Points, double Borrow, double Dump, double Cost)
{
    public static MassChart Parse(string json, Guid drawing)
    {
        using var file = JsonDocument.Parse(json);
        var root = file.RootElement;
        static void Check(bool ok)
        {
            if (!ok) throw new InvalidDataException("Verifica el dibujo, la revisión y el balance del diagrama.");
        }
        static double Quantity(JsonElement element, string key)
        {
            double v = element.GetProperty(key).GetDouble();
            Check(v >= 0 && v < 1e15);
            return v;
        }
        Check(root.GetProperty("schema").GetString()=="Lumora.Mass.1" &&
              root.GetProperty("complete").GetBoolean() && drawing!=Guid.Empty &&
              root.GetProperty("drawing").GetGuid()==drawing);
        var corridor = root.GetProperty("corridor").GetString() ?? "";
        var region = root.GetProperty("region").GetString() ?? "";
        var hash = root.GetProperty("hash").GetString() ?? "";
        var revision = root.GetProperty("revision").GetInt32();
        Check(Regex.IsMatch(corridor, @"^CORRIDOR/[0-9A-Fa-f]{1,15}\z") &&
              Regex.IsMatch(region, @"^[0-9]{1,6}/[0-9]{1,6}\z") &&
              Regex.IsMatch(hash, @"^[0-9a-f]{64}\z") && revision>0);
        var rows = root.GetProperty("parts");
        Check(rows.GetArrayLength() is >=1 and <=500);
        var points = new List<MassPoint>();
        double total=0, cost=0;
        double ratio = Quantity(root.GetProperty("config"),"ratio");
        Check(ratio is >= .0001 and <= 10);
        foreach (var r in rows.EnumerateArray())
        {
            double start=r.GetProperty("start").GetDouble(), end=r.GetProperty("end").GetDouble();
            if (points.Count==0) points.Add(new(start,0));
            Check(start==points[^1].Station && end>start && Math.Abs(start)<1e10 && Math.Abs(end)<1e10);
            total += Quantity(r,"cut") - Quantity(r,"fill")/ratio;
            cost += Quantity(r,"cost");
            Check(Math.Abs(total-r.GetProperty("balance").GetDouble()) < .001 && Quantity(r,"pending")==0);
            points.Add(new(end,r.GetProperty("balance").GetDouble()));
        }
        double borrow=Quantity(root,"borrow"), dump=Quantity(root,"dump");
        Check(Math.Abs(cost-Quantity(root,"cost"))<.01 && Math.Abs(total+borrow-dump)<.001);
        return new(region,Convert.ToInt64(corridor[9..],16),revision,hash,points,borrow,dump,cost);
    }
}
