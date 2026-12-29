using System.Text.Json;
using Lumora.Civil3D;
using Xunit;

public class AlternativeAxisTests
{
    [Theory]
    [InlineData(1)]
    [InlineData(-1)]
    public void RecreatesTangentTieInsFromTheDrawingAndRejectsStaleGeometry(int side)
    {
        // 180 m circular arc, 1 radian. Independent fixed-station Euler solution from Blender.
        const double r=164.63307276959702, length=75;
        double k=side/r, ts=150-(r+length)/2, pc=ts+length, pt=300-pc, st=300-ts;
        var data=JsonSerializer.SerializeToElement(new {
            option=4, shift=.590962429,
            source=new double[][] { [60,60,240,240,180,side] },
            segments=new double[][] { [0,ts,0,0],[ts,pc,0,k],[pc,pt,k,k],[pt,st,k,0],[st,300,0,0] }
        });
        var bends=new[]{new AxisBend(ts,pc,pt,st,k)};
        var axis=new AlternativeAxis(data,1,bends);
        const double x=785321, y=9978123;
        var ex=x+side*180*(Math.Cos(1)-1);
        var ey=y+60+180*Math.Sin(1);
        (double pk,double x,double y,double t)[] sections=[
            (0,x,y,0),(60,x,y+60,0),(240,ex,ey,side),
            (300,ex-side*60*Math.Sin(1),ey+60*Math.Cos(1),side)];
        axis.Verify(sections);
        Assert.Equal(2,axis.Lines.Count);
        Assert.InRange(axis.Shift,.590,.592);
        Assert.Equal(sections[3].x,axis.At(300).X,5);
        Assert.Equal(sections[3].y,axis.At(300).Y,5);
        Assert.Throws<InvalidDataException>(()=>new AlternativeAxis(data,.2,bends).Verify(sections));
        sections[1].x+=.03;
        Assert.Throws<InvalidDataException>(()=>axis.Verify(sections));
    }
}
