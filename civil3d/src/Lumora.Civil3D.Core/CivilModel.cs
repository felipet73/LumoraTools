namespace Lumora.Civil3D;

/// <summary>Plain data read from Civil 3D (no Autodesk types, so it can be tested anywhere).</summary>
public sealed record AlignmentData(
    string Name,
    double Length,
    double StartStation,
    double EndStation,
    int Profiles,
    IReadOnlyList<StationPoint> Points);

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
    public string? DrawingId { get; init; }
}
