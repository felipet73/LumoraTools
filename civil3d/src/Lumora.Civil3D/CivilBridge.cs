using System.Diagnostics;
using System.IO;
using System.Text;
using Acad = Autodesk.AutoCAD.ApplicationServices.Core.Application;

namespace Lumora.Civil3D;

/// <summary>Answers the panel's <c>lumora.civil3d.*</c> messages on AutoCAD's UI thread.</summary>
internal static class CivilBridge
{
    internal static string? Respond(string json)
    {
        var request = CivilProtocol.Parse(json);
        if (request is null) return null;
        try
        {
            var en = CivilProtocol.Text(request, "locale") == "en";
            return request.Action switch
            {
                "hello" => CivilProtocol.Ok(request, new { host = "Civil3D" }),
                "info" => CivilProtocol.Ok(request, CivilProtocol.Info(Read(false))),
                "takeoff" => CivilProtocol.Ok(request, CivilProtocol.Tables(Read(false), en)),
                "export" => Export(request),
                "openUrl" => OpenUrl(request),
                _ => CivilProtocol.Fail(request, "UNKNOWN_ACTION"),
            };
        }
        catch (CivilException error)
        {
            return CivilProtocol.Fail(request, error.Code);
        }
        catch (Exception error)
        {
            Acad.DocumentManager.MdiActiveDocument?.Editor.WriteMessage($"\nLumora · {error.Message}\n");
            return CivilProtocol.Fail(request, "HOST_ERROR");
        }
    }

    private static DrawingData Read(bool withGeometry)
    {
        var document = Acad.DocumentManager.MdiActiveDocument ?? throw new CivilException("NO_DOCUMENT");
        return CivilReader.Read(document, withGeometry);
    }

    private static string Export(CivilProtocol.Request request)
    {
        if (CivilProtocol.Text(request, "format") != "landxml")
            return CivilProtocol.Fail(request, "EXPORT_UNSUPPORTED");
        var drawing = Read(true);
        if (!drawing.Alignments.Any(a => a.Points.Count >= 2) && !drawing.Surfaces.Any(s => s.Triangles.Count > 0) && drawing.Items.Count == 0)
            return CivilProtocol.Fail(request, "NO_ELEMENTS");
        string xml;
        try { xml = LandXmlWriter.Write(drawing, DateTime.Now); }
        catch (InvalidDataException) { return CivilProtocol.Fail(request, "CIVIL_UNITS"); }
        if (Encoding.UTF8.GetByteCount(xml) > 32 * 1024 * 1024) return CivilProtocol.Fail(request, "SITE_LIMIT");
        var name = Path.GetFileNameWithoutExtension(drawing.Document) + ".xml";
        return CivilProtocol.Ok(request, new
        {
            name,
            mime = "application/xml",
            base64 = Convert.ToBase64String(Encoding.UTF8.GetBytes(xml)),
        });
    }

    private static string OpenUrl(CivilProtocol.Request request)
    {
        var url = CivilProtocol.Text(request, "url");
        if (!CivilProtocol.IsSafeUrl(url)) return CivilProtocol.Fail(request, "INVALID_URL");
        Process.Start(new ProcessStartInfo(url!) { UseShellExecute = true });
        return CivilProtocol.Ok(request, true);
    }
}
