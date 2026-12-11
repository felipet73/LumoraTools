using System.Collections.Generic;

namespace Lumora.Navisworks
{
    /// <summary>One model appended to the Navisworks document (plain data, testable anywhere).</summary>
    public sealed record ModelData(
        string Name,
        string SourceFile,
        string Units,
        int Items,
        int Geometry,
        IReadOnlyDictionary<string, int> Categories);

    /// <summary>The open Navisworks document.</summary>
    public sealed record DocumentData(string Document, string Version, IReadOnlyList<ModelData> Models)
    {
        public bool IsEmpty => Models.Count == 0;
    }
}
