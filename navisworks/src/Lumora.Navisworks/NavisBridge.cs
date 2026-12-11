using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using Autodesk.Navisworks.Api;
using NavisApp = Autodesk.Navisworks.Api.Application;

namespace Lumora.Navisworks
{
    /// <summary>Answers the panel's <c>lumora.navisworks.*</c> messages on Navisworks' UI thread.</summary>
    internal static class NavisBridge
    {
        /// <summary>Stop counting after this many items so very large federations stay responsive.</summary>
        private const int MaxItems = 250_000;

        /// <summary>Models sent from Lumora live here, so Navisworks can refresh them later.</summary>
        private static string ModelsFolder => Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Lumora", "Navisworks", "Modelos");

        internal static string? Respond(string json)
        {
            var request = NavisProtocol.Parse(json);
            if (request is null) return null;
            try
            {
                var en = NavisProtocol.Text(request, "locale") == "en";
                return request.Action switch
                {
                    "hello" => NavisProtocol.Ok(request, new { host = NavisProtocol.Host }),
                    "info" => NavisProtocol.Ok(request, NavisProtocol.Info(Read())),
                    "takeoff" => NavisProtocol.Ok(request, NavisProtocol.Tables(RequireModels(), en)),
                    "export" => Export(request),
                    "append" => Append(request),
                    "openUrl" => OpenUrl(request),
                    _ => NavisProtocol.Fail(request, "UNKNOWN_ACTION"),
                };
            }
            catch (NavisException error)
            {
                return NavisProtocol.Fail(request, error.Code);
            }
            catch (Exception error)
            {
                Trace.WriteLine("Lumora · " + error);
                return NavisProtocol.Fail(request, "HOST_ERROR");
            }
        }

        private static Document Active() => NavisApp.ActiveDocument ?? throw new NavisException("NO_DOCUMENT");

        private static DocumentData Read()
        {
            var document = Active();
            var models = new List<ModelData>();
            var budget = MaxItems;
            foreach (Model model in document.Models)
            {
                var categories = new Dictionary<string, int>(StringComparer.CurrentCultureIgnoreCase);
                int items = 0, geometry = 0;
                foreach (var item in model.RootItem.DescendantsAndSelf)
                {
                    if (budget-- <= 0) break;
                    items++;
                    if (!item.HasGeometry) continue;
                    geometry++;
                    var category = string.IsNullOrWhiteSpace(item.ClassDisplayName) ? "—" : item.ClassDisplayName;
                    categories[category] = categories.TryGetValue(category, out var n) ? n + 1 : 1;
                }
                var source = string.IsNullOrEmpty(model.SourceFileName) ? model.FileName : model.SourceFileName;
                models.Add(new ModelData(
                    Path.GetFileName(source ?? model.RootItem.DisplayName),
                    source ?? string.Empty,
                    model.Units.ToString(),
                    items,
                    geometry,
                    categories));
            }
            var name = string.IsNullOrEmpty(document.FileName) ? document.Title : Path.GetFileName(document.FileName);
            var version = typeof(NavisApp).Assembly.GetName().Version?.ToString() ?? string.Empty;
            return new DocumentData(name ?? string.Empty, version, models);
        }

        private static DocumentData RequireModels()
        {
            var data = Read();
            if (data.IsEmpty) throw new NavisException("NO_ELEMENTS");
            return data;
        }

        /// <summary>Publishes the federated model as NWD and returns it to the panel, which saves it in Lumora.</summary>
        private static string Export(NavisProtocol.Request request)
        {
            if (NavisProtocol.Text(request, "format") != "nwd") return NavisProtocol.Fail(request, "EXPORT_UNSUPPORTED");
            var document = Active();
            if (document.Models.Count == 0) return NavisProtocol.Fail(request, "NO_ELEMENTS");
            var baseName = string.IsNullOrEmpty(document.FileName)
                ? "Lumora"
                : Path.GetFileNameWithoutExtension(document.FileName);
            var folder = Path.Combine(Path.GetTempPath(), "Lumora", "Navisworks", Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(folder);
            var path = Path.Combine(folder, ModelFiles.SafeName(baseName + ".nwd"));
            try
            {
                // Publishing writes a NWD without changing the file the user has open.
                document.PublishFile(path, new PublishProperties { Title = baseName });
                var bytes = File.ReadAllBytes(path);
                if (bytes.LongLength > ModelFiles.MaxBytes) return NavisProtocol.Fail(request, "FILE_TOO_LARGE");
                return NavisProtocol.Ok(request, new
                {
                    name = Path.GetFileName(path),
                    mime = "application/octet-stream",
                    base64 = Convert.ToBase64String(bytes),
                });
            }
            finally
            {
                try { Directory.Delete(folder, true); } catch (IOException) { } catch (UnauthorizedAccessException) { }
            }
        }

        /// <summary>Appends a Lumora model (Blender IFC, Revit, DWG, NWC…) to the open document.</summary>
        private static string Append(NavisProtocol.Request request)
        {
            var name = NavisProtocol.Text(request, "name");
            if (!ModelFiles.IsAppendable(name)) return NavisProtocol.Fail(request, "FORMAT_UNSUPPORTED");
            var document = Active();
            var bytes = ModelFiles.Decode(NavisProtocol.Text(request, "base64"));
            var path = ModelFiles.Store(ModelsFolder, name!, bytes);
            var existing = document.Models.Cast<Model>().Any(m =>
                string.Equals(m.SourceFileName, path, StringComparison.OrdinalIgnoreCase)
                || string.Equals(m.FileName, path, StringComparison.OrdinalIgnoreCase));
            if (existing)
                // The file on disk was replaced; Navisworks re-reads it with Home › Refresh.
                return NavisProtocol.Ok(request, new
                {
                    message = $"{Path.GetFileName(path)} se actualizó en disco. En Navisworks pulsa Inicio › Actualizar para verlo.",
                });
            document.AppendFile(path);
            return NavisProtocol.Ok(request, new { message = $"{Path.GetFileName(path)} agregado al modelo de Navisworks." });
        }

        private static string OpenUrl(NavisProtocol.Request request)
        {
            var url = NavisProtocol.Text(request, "url");
            if (!NavisProtocol.IsSafeUrl(url)) return NavisProtocol.Fail(request, "INVALID_URL");
            Process.Start(new ProcessStartInfo(url!) { UseShellExecute = true });
            return NavisProtocol.Ok(request, true);
        }
    }
}
