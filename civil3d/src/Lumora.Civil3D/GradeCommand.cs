using System.Collections;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Runtime;
using Acad = Autodesk.AutoCAD.ApplicationServices.Core.Application;

namespace Lumora.Civil3D;

public sealed partial class CivilApplication
{
    static void DrawWorkGuides(Database db,Transaction tx,RoadProject project,double unit)
    {
        var table=(BlockTable)tx.GetObject(db.BlockTableId,OpenMode.ForRead);
        var space=(BlockTableRecord)tx.GetObject(table[BlockTableRecord.ModelSpace],OpenMode.ForWrite);
        foreach(var guide in project.Guides)
        {
            var pts=new Autodesk.AutoCAD.Geometry.Point3dCollection();
            foreach(var p in guide.Points)
                pts.Add(new Autodesk.AutoCAD.Geometry.Point3d(p.X/unit,p.Y/unit,p.Z/unit));
            using var line=new Polyline3d(Poly3dType.SimplePoly,pts,false);
            line.SetDatabaseDefaults(db);
            line.ColorIndex=guide.Label.StartsWith("Armado · ")?(short)3:guide.Label.StartsWith("PK ")?(short)4:(short)30;
            space.AppendEntity(line);
            tx.AddNewlyCreatedDBObject(line,true);
        }
    }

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
            var inventory=proposal.Project==null ? null : CivilReader.Read(doc,true,networksOnly:true);
            using var tx = db.TransactionManager.StartTransaction();
            var corridorId=db.GetObjectId(false,new Handle(chart.Handle),0);
            var corridor = tx.GetObject(corridorId, OpenMode.ForRead);
            var index = int.Parse(chart.Region.Split('/')[0]) - 1;
            if (corridor.GetType().Name != "Corridor" || index < 0 ||
                CivilGeometry.Property(corridor,"Baselines") is not IEnumerable baselines ||
                CivilGeometry.Corridor(corridor,chart.Handle.ToString("X")) is not { } data)
                throw new InvalidOperationException("No se encontró el corredor de origen.");
            var unit = db.Insunits == UnitsValue.Undefined ? 1d :
                UnitsConverter.GetConversionFactor(db.Insunits, UnitsValue.Meters);
            proposal.VerifySections(data.Sections, unit);
            if (proposal.Project is { } project)
            {
                project.VerifyNetworks(inventory!.Items,unit);
                VerifyParcels(db,tx,project,unit);
                editor.WriteMessage($"\nTierras USD {project.Earth:0.00} · Predios USD {project.Acquisition:0.00} · Área sin catastro {project.Unmapped:0.00} m²");
                editor.WriteMessage($"\nInterferencias a revisar {project.Conflicts} · FS inicial mínimo {project.Safety:0.00} · Estimación preliminar.");
                if (project.Guides.Count>0)
                {
                    editor.WriteMessage($"\nObras incluidas USD {project.WorksCost:0.00} · {project.Guides.Count} guías 3D de anteproyecto.");
                    foreach(var guide in project.Guides.Take(20)) editor.WriteMessage("\n"+guide.Label);
                }
                foreach(var result in project.HydraulicResults) editor.WriteMessage("\n"+result);
                if(project.Conduits.Count+project.Supports.Count>0)
                    editor.WriteMessage($"\nSe generarán cuerpos de anteproyecto para {project.Conduits.Count} conductos y {project.Supports.Count} tratamientos.");
                foreach(var warning in project.Warnings.Concat(inventory.Warnings))
                    editor.WriteMessage("\nAviso · "+warning);
            }
            var baseline = baselines.Cast<object>().ElementAt(index);
            if (CivilGeometry.Property(baseline,"AlignmentId") is not ObjectId axisId || axisId.IsNull ||
                CivilGeometry.Property(baseline,"ProfileId") is not ObjectId profileId || profileId.IsNull)
                throw new InvalidOperationException("Se necesita una línea base de alineamiento y perfil.");
            var source = tx.GetObject(profileId, OpenMode.ForRead);
            var axis = tx.GetObject(axisId, OpenMode.ForRead);
            var name = $"Lumora-{chart.Handle:X}-{chart.Region.Replace('/','-')}-R{chart.Revision}";
            string[] names = proposal.Roll == null ? [name] : [name,name+"-Izq",name+"-Der"];
            if (CivilGeometry.Invoke(axis,"GetProfileIds") is not IEnumerable ids ||
                ids.Cast<ObjectId>().Any(id => names.Contains(CivilGeometry.Property(tx.GetObject(id,OpenMode.ForRead),"Name") as string,StringComparer.OrdinalIgnoreCase)))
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
            var roll = proposal.Roll;
            var extra = roll == null ? "" : $" y dos perfiles de borde con {roll.Count} curvas horizontales";
            if (roll?.Alignment is { } design)
                extra += $" sobre un eje nuevo · desplazamiento máx. {design.Shift:0.###} m";
            if (proposal.Project?.Guides.Count>0) extra+=" y guías 3D de obras";
            var answer = editor.GetKeywords(
                $"\n{name} · {z.Length} puntos · {proposal.Hours:0.##} h · USD {chart.Cost:0.00}. ¿Crear perfil alternativo con {proposal.Curves.Count} parábolas{extra} sin cambiar el corredor? [Si/No] <No>: ","Si No");
            if (answer.Status != PromptStatus.OK || answer.StringResult != "Si") return;
            if (roll?.Alignment!=null)
                axisId=CreateDesignAxis(tx,civil!,axis,name+"-Eje",roll,unit);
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
            var edgeIds=new ObjectId[2];
            if (roll != null)
            {
                // Independent native layout profiles, never overwrite a baseline or its targets.
                var offset=z[0]-proposal.Points[0].Original;
                foreach (int side in new[]{1,2})
                {
                    if (create!.Invoke(null,new object[]{names[side],axisId,layer,style,labelSet}) is not ObjectId edgeId)
                        throw new InvalidOperationException("No se pudo crear el perfil de borde.");
                    edgeIds[side-1]=edgeId;
                    var edge = tx.GetObject(edgeId,OpenMode.ForWrite);
                    var pv = CivilGeometry.Property(edge,"PVIs") ?? throw new InvalidOperationException("Faltan PVI de borde.");
                    foreach (var point in roll.Edges)
                    {
                        var elevation = (side==1 ? point.Left : point.Right)+offset;
                        if (CivilGeometry.Invoke(pv,"AddPVI",point.Station/unit,elevation/unit)==null)
                            throw new InvalidOperationException($"Error en {names[side]} PK {point.Station:0.###}");
                    }
                    foreach (var point in roll.Edges)
                        if (CivilGeometry.Invoke(edge,"ElevationAt",point.Station/unit) is not double actual ||
                            !(Math.Abs(actual*unit-offset-(side==1 ? point.Left : point.Right))<.001))
                            throw new InvalidOperationException($"Verifica el borde en PK {point.Station:0.###}.");
                }
            }
            if (proposal.Project?.Guides.Count>0) {
                DrawWorkGuides(db,tx,proposal.Project,unit);
                DrawBodies(db,tx,proposal.Project,proposal.Terrain,unit);
            }
            tx.Commit();
            editor.WriteMessage($"\nPerfil {name} creado. Revisa curvas verticales, drenaje y gálibos.");
            if (roll != null)
            {
                editor.WriteMessage($"\nBordes {names[1]} y {names[2]} creados · {roll.SpiralCount} clotoides.");
                if (roll.Alignment!=null)
                {
                    editor.WriteMessage("\nEje alternativo y perfiles independientes. Se mantiene la línea base original.");
                    return;
                }
                try { ConnectEdges(db,editor,corridorId,axisId,newId,edgeIds,proposal,unit,z[0]-proposal.Points[0].Original); }
                catch (System.Exception ex)
                {
                    editor.WriteMessage("\nPerfiles disponibles. Se mantuvo el corredor original. "+ex.GetBaseException().Message);
                }
            }
        }
        catch (System.Exception ex)
        {
            editor.WriteMessage("\nLumora · Se conservó el perfil original. " + ex.GetBaseException().Message);
        }
    }
}
