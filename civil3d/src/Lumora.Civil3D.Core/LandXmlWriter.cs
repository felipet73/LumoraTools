using System.Globalization;
using System.Xml;
using System.Text.Json;

namespace Lumora.Civil3D;

/// <summary>Writes surfaces (TIN) and alignments (sampled as lines) as LandXML 1.2.</summary>
public static class LandXmlWriter
{
    private const string Ns = "http://www.landxml.org/schema/LandXML-1.2";

    public static string Write(DrawingData drawing, DateTime now)
    {
        // Preserve international feet. Convert all other supported drawings
        // to metres, including the stationing and the area metadata.
        var (metric, factor) = drawing.Units.Trim().ToLowerInvariant() switch
        {
            "m" or "meter" or "meters" => (true, 1d),
            "mm" or "millimeters" => (true, 0.001),
            "cm" or "centimeters" => (true, 0.01),
            "kilometers" or "km" => (true, 1000d),
            "pulgadas" or "inches" or "in" => (true, 0.0254),
            "pie" or "pies" or "ft" or "foot" or "feet" => (false, 1d),
            "ussurveyfeet" or "ussurveyfoot" => (true, 1200d / 3937),
            _ => throw new InvalidDataException("CIVIL_UNITS"),
        };
        var settings = new XmlWriterSettings { Indent = true, Encoding = new System.Text.UTF8Encoding(false) };
        using var stream = new MemoryStream();
        using (var w = XmlWriter.Create(stream, settings))
        {
            w.WriteStartDocument();
            w.WriteStartElement("LandXML", Ns);
            w.WriteAttributeString("version", "1.2");
            w.WriteAttributeString("date", now.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture));
            w.WriteAttributeString("time", now.ToString("HH:mm:ss", CultureInfo.InvariantCulture));
            w.WriteStartElement("Units", Ns);
            if (metric)
            {
                w.WriteStartElement("Metric", Ns);
                w.WriteAttributeString("linearUnit", "meter");
                w.WriteAttributeString("areaUnit", "squareMeter");
                w.WriteAttributeString("volumeUnit", "cubicMeter");
            }
            else
            {
                w.WriteStartElement("Imperial", Ns);
                w.WriteAttributeString("linearUnit", "foot");
                w.WriteAttributeString("areaUnit", "squareFoot");
                w.WriteAttributeString("volumeUnit", "cubicYard");
            }
            w.WriteAttributeString("angularUnit", "decimal degrees");
            w.WriteAttributeString("directionUnit", "decimal degrees");
            w.WriteEndElement();
            w.WriteEndElement();
            w.WriteStartElement("Project", Ns);
            w.WriteAttributeString("name", Path.GetFileNameWithoutExtension(drawing.Document));
            if (!string.IsNullOrWhiteSpace(drawing.DrawingId))
            {
                w.WriteStartElement("Feature", Ns);
                w.WriteAttributeString("code", "Lumora");
                w.WriteStartElement("Property", Ns);
                w.WriteAttributeString("label", "drawingId");
                w.WriteAttributeString("value", drawing.DrawingId);
                w.WriteEndElement();
                w.WriteEndElement();
            }
            // LandXML Feature extension. All ordinates follow the declared linear unit.
            if (drawing.Items.Count > 0 || drawing.Warnings.Count > 0)
            {
                w.WriteStartElement("Feature", Ns);
                w.WriteAttributeString("code", "Lumora.Civil.1");
                void Property(string label, string value)
                {
                    w.WriteStartElement("Property", Ns);
                    w.WriteAttributeString("label", label);
                    w.WriteAttributeString("value", value);
                    w.WriteEndElement();
                }
                IEnumerable<double[]> Section(IEnumerable<SectionPoint> points) =>
                    points.Select(p => new[] { p.Offset*factor, p.XYZ.X*factor, p.XYZ.Y*factor, p.XYZ.Z*factor });
                foreach (var item in drawing.Items)
                    Property("item", JsonSerializer.Serialize(new
                    {
                        kind = item.Kind, id = item.Handle, name = item.Name, parent = item.Parent,
                        diameter = item.Diameter * factor, start = item.Start, end = item.End, codes = item.Codes,
                        sections = item.Sections.Select(s => new
                        {
                            region = s.Region, pk = s.Station*factor, top = Section(s.Top), datum = Section(s.Datum),
                            layers = s.Layers?.Select(layer => new
                            {
                                code = layer.Code, area = layer.Area * factor * factor, shapes = layer.Shapes
                            })
                        }),
                        paths = item.Paths.Select(path => path.Select(p => new[] { p.X * factor, p.Y * factor, p.Z * factor }))
                    }));
                foreach (var warning in drawing.Warnings.Distinct().Take(100)) Property("warning", warning);
                w.WriteEndElement();
            }
            w.WriteEndElement();
            w.WriteStartElement("Application", Ns);
            w.WriteAttributeString("name", "Lumora para Civil 3D");
            w.WriteAttributeString("manufacturer", "Lumora");
            w.WriteAttributeString("version", "0.219.0");
            w.WriteEndElement();

            var tins = drawing.Surfaces.Where(s => s.Triangles.Count > 0).ToList();
            if (tins.Count > 0)
            {
                w.WriteStartElement("Surfaces", Ns);
                foreach (var s in tins) WriteSurface(w, s, factor);
                w.WriteEndElement();
            }
            if (drawing.Alignments.Count > 0)
            {
                w.WriteStartElement("Alignments", Ns);
                foreach (var a in drawing.Alignments.Where(a => a.Points.Count >= 2)) WriteAlignment(w, a, factor);
                w.WriteEndElement();
            }
            w.WriteEndElement();
            w.WriteEndDocument();
        }
        return System.Text.Encoding.UTF8.GetString(stream.ToArray());
    }

    private static string N(double v) => v.ToString("0.######", CultureInfo.InvariantCulture);

    private static void WriteSurface(XmlWriter w, SurfaceData s, double f)
    {
        var ids = new Dictionary<Point3, int>();
        var faces = new List<(int, int, int)>();
        int Id(Point3 p)
        {
            if (!ids.TryGetValue(p, out var id)) ids[p] = id = ids.Count + 1;
            return id;
        }
        foreach (var (a, b, c) in s.Triangles) faces.Add((Id(a), Id(b), Id(c)));

        w.WriteStartElement("Surface", Ns);
        w.WriteAttributeString("name", s.Name);
        if (!string.IsNullOrWhiteSpace(s.Handle)) w.WriteAttributeString("oID", s.Handle);
        w.WriteStartElement("Definition", Ns);
        w.WriteAttributeString("surfType", "TIN");
        if (s.Area2d is { } a2) w.WriteAttributeString("area2DSurf", N(a2 * f * f));
        if (s.Area3d is { } a3) w.WriteAttributeString("area3DSurf", N(a3 * f * f));
        if (s.MinElevation is { } zmin) w.WriteAttributeString("elevMin", N(zmin * f));
        if (s.MaxElevation is { } zmax) w.WriteAttributeString("elevMax", N(zmax * f));
        w.WriteStartElement("Pnts", Ns);
        foreach (var (p, id) in ids)
        {
            w.WriteStartElement("P", Ns);
            w.WriteAttributeString("id", id.ToString(CultureInfo.InvariantCulture));
            // LandXML points are "northing easting elevation".
            w.WriteString($"{N(p.Y * f)} {N(p.X * f)} {N(p.Z * f)}");
            w.WriteEndElement();
        }
        w.WriteEndElement();
        w.WriteStartElement("Faces", Ns);
        foreach (var (i, j, k) in faces)
            w.WriteElementString("F", Ns, $"{i} {j} {k}");
        w.WriteEndElement();
        w.WriteEndElement();
        w.WriteEndElement();
    }

    private static void WriteAlignment(XmlWriter w, AlignmentData a, double f)
    {
        w.WriteStartElement("Alignment", Ns);
        w.WriteAttributeString("name", a.Name);
        if (!string.IsNullOrWhiteSpace(a.Handle)) w.WriteAttributeString("oID", a.Handle);
        w.WriteAttributeString("length", N(a.Length * f));
        w.WriteAttributeString("staStart", N(a.StartStation * f));
        w.WriteStartElement("CoordGeom", Ns);
        for (var i = 1; i < a.Points.Count; i++)
        {
            var p = a.Points[i - 1];
            var q = a.Points[i];
            w.WriteStartElement("Line", Ns);
            w.WriteAttributeString("staStart", N(p.Station * f));
            w.WriteAttributeString("length", N((q.Station - p.Station) * f));
            w.WriteElementString("Start", Ns, $"{N(p.Y * f)} {N(p.X * f)}");
            w.WriteElementString("End", Ns, $"{N(q.Y * f)} {N(q.X * f)}");
            w.WriteEndElement();
        }
        w.WriteEndElement();
        if (a.Sections.Count > 0)
        {
            w.WriteStartElement("Profile", Ns);
            w.WriteAttributeString("name", a.Name);
            foreach (var section in a.Sections)
            {
                // Sample the evaluated Civil profile, including vertical curves. Never imply native PVIs.
                w.WriteStartElement("ProfSurf", Ns);
                w.WriteAttributeString("name", section.Name);
                w.WriteAttributeString("oID", section.Handle);
                w.WriteAttributeString("desc", "Lumora." + section.Kind);
                w.WriteElementString("PntList2D", Ns, string.Join(" ", section.Samples.Select(
                    p => N(p.Station * f) + " " + N(p.Elevation * f))));
                w.WriteEndElement();
            }
            w.WriteEndElement();
        }
        w.WriteEndElement();
    }
}
