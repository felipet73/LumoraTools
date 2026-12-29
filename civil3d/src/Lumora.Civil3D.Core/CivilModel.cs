namespace Lumora.Civil3D;

/// <summary>Plain data read from Civil 3D (no Autodesk types, so it can be tested anywhere).</summary>
public sealed record AlignmentData(
    string Name,
    double Length,
    double StartStation,
    double EndStation,
    int Profiles,
    IReadOnlyList<StationPoint> Points)
{
    public string? Handle { get; init; }
    public IReadOnlyList<LongSection> Sections { get; init; } = [];
}

public sealed record LongSection(string Handle, string Name, string Kind, IReadOnlyList<(double Station, double Elevation)> Samples);

public readonly record struct SectionPoint(double Offset, Point3 XYZ);
public sealed record CrossSection(string Region, double? Station,
    IReadOnlyList<SectionPoint> Top, IReadOnlyList<SectionPoint> Datum)
{
    // Null means unsupported or incomplete shapes, never an area of zero.
    public IReadOnlyList<LayerArea>? Layers { get; init; }
}
public sealed record LayerArea(string Code, double Area, int Shapes);

// A path is independent of its neighbours. A missing section never becomes a connector.
public sealed record CivilItem(string Kind, string Handle, string Name, string Parent,
    IReadOnlyList<IReadOnlyList<Point3>> Paths, double Diameter = 0, string Start = "", string End = "")
{
    public IReadOnlyList<CrossSection> Sections { get; init; } = [];
    public IReadOnlyList<string> Codes { get; init; } = [];
}

public readonly record struct StationPoint(double Station, double X, double Y);

public readonly record struct Point3(double X, double Y, double Z);

public sealed record SurfaceData(
    string Name,
    string Kind,
    int PointCount,
    double? Area2d,
    double? Area3d,
    double? MinElevation,
    double? MaxElevation,
    double? Cut,
    double? Fill,
    IReadOnlyList<(Point3 A, Point3 B, Point3 C)> Triangles)
{
    public string? Handle { get; init; }
    public bool IsVolume => Cut is not null || Fill is not null;
}

public sealed record DrawingData(
    string Document,
    string Version,
    string Units,
    IReadOnlyList<AlignmentData> Alignments,
    IReadOnlyList<SurfaceData> Surfaces)
{
    public IReadOnlyList<CivilItem> Items { get; init; } = [];
    public IReadOnlyList<string> Warnings { get; init; } = [];
    public string? DrawingId { get; init; }
}
