using System.Text.Json;

namespace Lumora.Cad3D;

public sealed record SolidMesh(string Path, string Layer, string[] References, double[][] Points, List<int[]> Faces);

public sealed class CadPackage(Guid drawing)
{
    public string Format => "lumora-cad3d/1";
    public Guid Drawing { get; } = drawing;
    public List<SolidMesh> Solids { get; } = [];
    public List<string> Missing { get; } = [];
    private int count;
    private readonly HashSet<string> paths = new(StringComparer.OrdinalIgnoreCase);

    // MeshDataCollection encodes each face as a vertex count followed by zero-based indices.
    public void Add(string path, string layer, string[] references, double[][] points, int[] indices, bool mirror)
    {
        if (Solids.Count >= 2000 || points.Length > 750000 || !paths.Add(path))
            throw new InvalidDataException("Demasiadas piezas o identificador duplicado");
        var faces = new List<int[]>();
        for (int i = 0; i < indices.Length;)
        {
            if (indices[i++] != 3 || i + 3 > indices.Length || ++count > 250000)
                throw new InvalidDataException($"Malla no triangular o excesiva en {path}");
            int a = indices[i++], b = indices[i++], c = indices[i++];
            if (a < 0 || b < 0 || c < 0 || Math.Max(a, Math.Max(b,c)) >= points.Length || a==b || a==c || b==c)
                throw new InvalidDataException($"Índices inválidos en {path}");
            faces.Add(mirror ? [a,c,b] : [a,b,c]);
        }
        if (faces.Count == 0) throw new InvalidDataException($"Sin caras en {path}");
        Solids.Add(new(path, layer, references, points, faces));
    }

    public byte[] Export()
    {
        if (Drawing == Guid.Empty || Solids.Count == 0)
            throw new InvalidDataException($"Guarda el DWG y comprueba los sólidos. Referencias pendientes {Missing.Count}");
        var bytes = JsonSerializer.SerializeToUtf8Bytes(this, JsonSerializerOptions.Web);
        if (bytes.Length > 32*1024*1024)
            throw new InvalidDataException("Paquete superior a 32 MB. Divide el dibujo por zonas.");
        return bytes;
    }
}
