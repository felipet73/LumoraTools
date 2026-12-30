using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.Serialization.Json;

namespace Lumora.Structures
{
    public sealed class Member
    {
        public string id, name, profile, material, overrideName;
        // Read-only native context: ETABS story or Tekla phase number.
        public string sourceGroup;
        public LineLoad[] loads;
        public double[] start, end;
        // Optional idealized symmetric I. Height, width, web, flange in mm.
        public double[] section, normal;

        public void Validate()
        {
            LineLoad.Validate(loads);
            if (string.IsNullOrWhiteSpace(id) || id.Length > 128 || string.IsNullOrWhiteSpace(name)
                || name.Length > 256 || string.IsNullOrWhiteSpace(profile) || profile.Length > 256
                || (material ?? "").Length > 256 || (sourceGroup != null && (string.IsNullOrWhiteSpace(sourceGroup)
                    || sourceGroup.Length > 256 || sourceGroup.Contains("\0")))) throw new InvalidDataException("Identificación incompleta.");
            foreach (var point in new[] { start, end })
                if (point == null || point.Length != 3 || point.Any(x => !(Math.Abs(x) <= 1e10)))
                    throw new InvalidDataException("Coordenada inválida.");
            if (Length(Sub(end, start)) < 1) throw new InvalidDataException("Barra de menos de 1 mm.");
            if (section == null && normal == null) return;
            if (section == null || section.Length != 4 || section.Any(x => !(x > 0 && x <= 10000))
                || section[2] >= section[1] || 2 * section[3] >= section[0] || normal == null
                || normal.Length != 3 || !(Math.Abs(Length(normal) - 1) < 1e-5)
                || !(Math.Abs(Dot(Unit(Sub(end, start)), normal)) < 1e-5))
                throw new InvalidDataException("Sección o ejes incompatibles en " + name);
        }

        public static double[] Sub(double[] a, double[] b) => a.Zip(b, (x, y) => x - y).ToArray();
        public static double Dot(double[] a, double[] b) => a.Zip(b, (x, y) => x * y).Sum();
        public static double Length(double[] a) => Math.Sqrt(Dot(a, a));
        public static double[] Unit(double[] a)
        {
            double length = Length(a);
            if (!(length > 1e-9)) throw new InvalidDataException("Eje degenerado.");
            return a.Select(x => x / length).ToArray();
        }
        public static double[] Cross(double[] a, double[] b) => new[] {
            a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]
        };

        // CSI local 2 is vertical in the default horizontal frame and +X in a vertical frame.
        public double[] CsiNormal(double degrees)
        {
            var x = Unit(Sub(end, start));
            var up = Math.Abs(x[2]) > 0.999999 ? new[] { 1d, 0, 0 } : new[] { 0d, 0, 1 };
            var z = Unit(Cross(x, up));
            var y = Cross(z, x);
            double angle = degrees * Math.PI / 180;
            return z.Zip(y, (a, b) => a * Math.Cos(angle) - b * Math.Sin(angle)).ToArray();
        }
    }

    public sealed class Packet
    {
        public string schema = "lumora.members/1", units = "mm", source, model;
        public Member[] members;
        public void Validate(string host, string current)
        {
            if (schema != "lumora.members/1" || units != "mm" || source != host || model != current
                || string.IsNullOrWhiteSpace(model) || model.Length > 256)
                throw new InvalidDataException("Comprueba la aplicación, el modelo y las unidades del archivo.");
            if (members == null || members.Length < 1 || members.Length > 5000)
                throw new InvalidDataException("Selecciona entre 1 y 5000 barras rectas.");
            var ids = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (var row in members)
            {
                if (row == null || !ids.Add(row.id)) throw new InvalidDataException("Barra vacía o repetida.");
                row.Validate();
            }
        }
        public void Save(Stream stream)
        {
            Validate(source, model);
            new DataContractJsonSerializer(typeof(Packet)).WriteObject(stream, this);
        }
        public static Packet Read(Stream stream, string host, string model)
        {
            if (stream.Length > 8 * 1024 * 1024) throw new InvalidDataException("Archivo de más de 8 MiB.");
            var packet = (Packet)new DataContractJsonSerializer(typeof(Packet)).ReadObject(stream);
            if (packet == null) throw new InvalidDataException("Falta el paquete.");
            packet.Validate(host, model);
            return packet;
        }
        public static void Match(Member expected, Member actual)
        {
            if (actual == null || expected.id != actual.id || expected.sourceGroup != actual.sourceGroup || expected.profile != actual.profile ||
                Member.Length(Member.Sub(actual.start, expected.start)) > 0.1 ||
                Member.Length(Member.Sub(actual.end, expected.end)) > 0.1)
                throw new InvalidDataException("Barra ausente o modificada. Vuelve a exportar " + expected.name);
        }
    }
}
