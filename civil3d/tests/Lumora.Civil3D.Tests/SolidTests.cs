using System.Text.Json;
using Lumora.Cad3D;
using Xunit;

public class SolidTests
{
    [Fact]
    public void TwoInstancesOfAnXrefAndReflection()
    {
        var package = new CadPackage(Guid.NewGuid());
        double[][] points = [[1,2,3], [4,5,6], [0,0,0]];
        string[] refs = [Guid.NewGuid().ToString()];
        package.Add("1/AA","C",refs,points,[3,0,1,2],false);
        package.Add("2/AA","C",refs,points,[3,0,1,2],true);
        using var json = JsonDocument.Parse(package.Export());
        var solids = json.RootElement.GetProperty("solids");
        Assert.Equal(2, solids.GetArrayLength());
        Assert.Equal(2, solids[1].GetProperty("faces")[0][1].GetInt32());
        Assert.Equal(refs[0],solids[1].GetProperty("references")[0].GetString());
        Assert.Throws<InvalidDataException>(() => package.Add("2/AA","C",refs,points,[3,0,1,2],false));
    }

    [Fact]
    public void RejectTruncatedFacesAndMissingDrawings()
    {
        var package = new CadPackage(Guid.Empty);
        Assert.Throws<InvalidDataException>(() => package.Add("F","A",[],[],[3,0,1],false));
        Assert.Throws<InvalidDataException>(() => package.Export());
    }
}
