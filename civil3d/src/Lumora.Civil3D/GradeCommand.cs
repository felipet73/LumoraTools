using System.Collections;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Runtime;
using Acad = Autodesk.AutoCAD.ApplicationServices.Core.Application;

namespace Lumora.Civil3D;

public sealed partial class CivilApplication
{
    // Civil 3D assemblies are resolved by the host at runtime, like CivilReader.
    [CommandMethod("LUMORARASANTE", CommandFlags.Modal)]
    public static void Grade()
    {
        var doc = Acad.DocumentManager.MdiActiveDocument;
        if (doc == null) return;
        var editor = doc.Editor;
        var db = doc.Database;
        var dialog = new Microsoft.Win32.OpenFileDialog { Title="Rasante optimizada de Lumora", Filter="Lumora Masas|*.json" };
        if (dialog.ShowDialog() != true) return;
        try
        {
            if (new System.IO.FileInfo(dialog.FileName).Length > 4194304)
                throw new InvalidOperationException("Archivo demasiado grande.");
            var proposal = GradeProposal.Parse(System.IO.File.ReadAllText(dialog.FileName), Guid.Parse(db.FingerprintGuid));
            var chart = proposal.Chart;
            using var tx = db.TransactionManager.StartTransaction();
            var corridor = tx.GetObject(db.GetObjectId(false,new Handle(chart.Handle),0), OpenMode.ForRead);
            var index = int.Parse(chart.Region.Split('/')[0]) - 1;
            if (corridor.GetType().Name != "Corridor" || index < 0 ||
                CivilGeometry.Property(corridor,"Baselines") is not IEnumerable baselines ||
                CivilGeometry.Corridor(corridor,chart.Handle.ToString("X")) is not { } data)
                throw new InvalidOperationException("No se encontró el corredor de origen.");
            var unit = db.Insunits == UnitsValue.Undefined ? 1d :
                UnitsConverter.GetConversionFactor(db.Insunits, UnitsValue.Meters);
            proposal.VerifySections(data.Sections, unit);
            var baseline = baselines.Cast<object>().ElementAt(index);
            if (CivilGeometry.Property(baseline,"AlignmentId") is not ObjectId axisId || axisId.IsNull ||
                CivilGeometry.Property(baseline,"ProfileId") is not ObjectId profileId || profileId.IsNull)
                throw new InvalidOperationException("Se necesita una línea base de alineamiento y perfil.");
            var source = tx.GetObject(profileId, OpenMode.ForRead);
            var axis = tx.GetObject(axisId, OpenMode.ForRead);
            var name = $"Lumora-{chart.Handle:X}-{chart.Region.Replace('/','-')}-R{chart.Revision}";
            if (CivilGeometry.Invoke(axis,"GetProfileIds") is not IEnumerable ids ||
                ids.Cast<ObjectId>().Any(id => string.Equals(CivilGeometry.Property(tx.GetObject(id,OpenMode.ForRead),"Name") as string,name,StringComparison.OrdinalIgnoreCase)))
                throw new InvalidOperationException("Verifica los perfiles del eje. Conserva o renombra la propuesta anterior antes de repetirla.");
            var z = proposal.Points.Select(p =>
                CivilGeometry.Invoke(source,"ElevationAt",p.Station/unit) is double level ? unit*level+p.Offset :
                throw new InvalidOperationException("La rasante original no cubre todas las progresivas.")).ToArray();
            proposal.VerifyGrades(z);
            var civil = Type.GetType("Autodesk.Civil.ApplicationServices.CivilApplication, AeccDbMgd",true)!
                .GetProperty("ActiveDocument")!.GetValue(null);
            var labels = CivilGeometry.Property(CivilGeometry.Property(CivilGeometry.Property(civil,"Styles"),
                "LabelSetStyles"),"ProfileLabelSetStyles");
            if (CivilGeometry.Property(source,"StyleId") is not ObjectId style ||
                CivilGeometry.Property(source,"LayerId") is not ObjectId layer ||
                labels?.GetType().GetProperty("Item",new[]{typeof(int)})?.GetValue(labels,new object[]{0}) is not ObjectId labelSet)
                throw new InvalidOperationException("Revisa los estilos de perfil y conjuntos de etiquetas.");
            var answer = editor.GetKeywords(
                $"\n{name} · {z.Length} puntos · {proposal.Hours:0.##} h · USD {chart.Cost:0.00}. ¿Crear perfil alternativo con {proposal.Curves.Count} parábolas sin cambiar el corredor? [Si/No] <No>: ","Si No");
            if (answer.Status != PromptStatus.OK || answer.StringResult != "Si") return;
            var profileType = Type.GetType("Autodesk.Civil.DatabaseServices.Profile, AeccDbMgd",true)!;
            var oid = typeof(ObjectId);
            var create = profileType.GetMethod("CreateByLayout",new[]{typeof(string),oid,oid,oid,oid});
            if (create?.Invoke(null,new object[]{name,axisId,layer,style,labelSet}) is not ObjectId newId)
                throw new InvalidOperationException("No se pudo crear el perfil de diseño.");
            var profile = tx.GetObject(newId,OpenMode.ForWrite);
            var pvis = CivilGeometry.Property(profile,"PVIs") ?? throw new InvalidOperationException("No se encontraron los PVI.");
            // Establish the complete domain before adding an interior symmetric parabola.
            foreach (int i in new[]{0,z.Length-1}.Concat(Enumerable.Range(1,z.Length-2)))
            {
                var pk=proposal.Points[i].Station/unit;
                var added=proposal.Curves.TryGetValue(i,out double length)
                    ? CivilGeometry.Invoke(pvis,"AddPVISymParabola",pk,z[i]/unit,length/unit)
                    : CivilGeometry.Invoke(pvis,"AddPVI",pk,z[i]/unit);
                if (added==null)
                    throw new InvalidOperationException($"No se pudo insertar el PVI o parábola {i+1}.");
            }
            foreach (var (station,elevation) in proposal.Checkpoints(z))
                if (CivilGeometry.Invoke(profile,"ElevationAt",station/unit) is not double actual ||
                    !(Math.Abs(actual*unit-elevation)<.001))
                    throw new InvalidOperationException($"La curva en PK {station:0.###} no reproduce la propuesta.");
            tx.Commit();
            editor.WriteMessage($"\nPerfil {name} creado. Revisa curvas verticales, drenaje y gálibos antes de asignarlo.");
        }
        catch (System.Exception ex)
        {
            editor.WriteMessage("\nLumora · Se conservó el perfil original. " + ex.GetBaseException().Message);
        }
    }
}
