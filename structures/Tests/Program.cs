using System;
using System.IO;
using System.Linq;
using Lumora.Structures;

static void Reject(Action a)
{
    try { a(); } catch (InvalidDataException) { return; }
    throw new Exception("Faltó rechazar una selección incompatible");
}

var column = new Member
{
    id = "A1",
    name = "Columna 1",
    profile = "I 580",
    material = "A572 Gr. 50",
    start = new double[] { 0, 0, 0 },
    end = new double[] { 0, 0, 3200 },
    section = new double[] { 580, 320, 20, 26 }
};
column.normal = column.CsiNormal(0);
var axis = new Member { id = "B2", name = "Viga 2", profile = "RHS", start = column.end, end = new double[] { 3000, 0, 3200 } };
if (column.normal[1] != 1 || axis.CsiNormal(0)[1] != -1 || Math.Abs(axis.CsiNormal(90)[2] + 1) > 1e-9)
    throw new Exception("Rotación incorrecta");
foreach (var host in new[] { "Tekla", "ETABS" })
{
    var packet = new Packet { source = host, model = "Pórtico 01", members = new[] { column, axis } };
    using var stream = new MemoryStream();
    packet.Save(stream);
    stream.Position = 0;
    var result = Packet.Read(stream, host, packet.model);
    Packet.Match(column, result.members[0]);
    Reject(() => result.Validate(host, "Otro"));
    Reject(() => result.Validate("Otro", packet.model));
    result.members[0].end[2] += 1;
    Reject(() => Packet.Match(column, result.members[0]));
    result.members[1].id = column.id;
    Reject(() => result.Validate(host, packet.model));
    if (args.Length > 0) File.WriteAllBytes(Path.Combine(args[0], host + ".json"), stream.ToArray());
    if (args.Length > 1)
    {
        using var back = File.OpenRead(Path.Combine(args[1], host + "-subset.json"));
        Packet.Match(column, Packet.Read(back, host, packet.model).members.Single());
    }
}
column.normal = new[] { 1d, 2, 3 };
Reject(column.Validate);
column.start[0] = double.NaN;
Reject(column.Validate);
Console.WriteLine("OK · identidad, coordenadas, giro, selección y rechazo de modelos distintos.");
