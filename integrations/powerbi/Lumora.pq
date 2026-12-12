section Lumora;

[DataSource.Kind="Lumora", Publish="Lumora.Publish"]
shared Lumora.Contents = Value.ReplaceType(LumoraImpl, LumoraType);

LumoraType = type function (
    baseUrl as (type text meta [Documentation.FieldCaption="URL de la fuente Lumora BI", Documentation.SampleValues={"https://bi.example.com/v1/sources/empresa-a/"}]),
    optional from as (type nullable date meta [DataSource.Path=false]),
    optional to as (type nullable date meta [DataSource.Path=false])
) as table;

LumoraImpl = (baseUrl as text, optional from as nullable date, optional to as nullable date) as table =>
    let
        Parts = Uri.Parts(baseUrl),
        Valid = Parts[Scheme] = "https" or (Parts[Scheme] = "http" and List.Contains({"localhost", "127.0.0.1", "::1"}, Parts[Host])),
        Checked = if not Valid or Record.FieldCount(Parts[Query]) <> 0 or Parts[Fragment] <> "" or not Text.EndsWith(Parts[Path], "/")
                  then error Error.Record("Lumora", "Usa la URL de fuente HTTPS terminada en /, sin query ni fragmento.") else baseUrl,
        Today = Date.From(DateTimeZone.FixedUtcNow()),
        Start = if from = null then Date.AddDays(Today, -30) else from,
        End = if to = null then Today else to,
        ReadPage = (after as number, until as nullable number) as record =>
            let
                Query = [from=Date.ToText(Start, "yyyy-MM-dd"), to=Date.ToText(End, "yyyy-MM-dd"), after=Text.From(after, "en-US"), limit="1000"],
                PageQuery = if until = null then Query else Record.AddField(Query, "until", Text.From(until, "en-US")),
                Raw = Web.Contents(Checked, [RelativePath="events", Query=PageQuery,
                    Headers=[Authorization="Bearer " & Extension.CurrentCredential()[Key], Accept="application/json"],
                    ManualCredentials=true, Timeout=#duration(0,0,0,30),
                    ManualStatusHandling={301,302,303,307,308,400,404,413,429,500,503}]),
                Status = Record.FieldOrDefault(Value.Metadata(Raw), "Response.Status", 200),
                Page = if Status <> 200 then error Error.Record("Lumora", "No se pudo leer la fuente BI.", Status) else Json.Document(Raw)
            in Page,
        First = ReadPage(0, null),
        Pages = List.Generate(() => [page=First, index=0], each [page] <> null,
            each if [page][nextAfter] = null then [page=null, index=[index]+1]
                 else if [index] >= 499 then error Error.Record("Lumora", "Reduce el rango: se alcanzó el límite de 500 páginas.")
                 else [page=ReadPage([page][nextAfter], First[until]), index=[index]+1], each [page][rows]),
        Rows = List.Combine(Pages),
        Table = Table.FromRows(Rows, {"id", "eventKey", "occurredAt", "date", "application", "action", "recordId", "version"}),
        Typed = Table.TransformColumnTypes(Table, {{"id", Int64.Type}, {"eventKey", type text}, {"occurredAt", type datetimezone},
            {"date", type date}, {"application", type text}, {"action", type text}, {"recordId", type text}, {"version", Int64.Type}}, "en-US")
    in Typed;

Lumora = [
    TestConnection = (dataSourcePath) => {"Lumora.Contents", dataSourcePath},
    Authentication = [Key = [KeyLabel="Clave de lectura de esta fuente BI (sin Bearer)"]],
    Label = "Lumora BI"
];

Lumora.Publish = [
    Beta = true,
    Category = "Other",
    ButtonText = {"Lumora BI", "Conectar con los eventos de Lumora"},
    LearnMoreUrl = "https://github.com/felipet73/LumoraTools",
    SourceImage = Lumora.Icons,
    SourceTypeImage = Lumora.Icons
];
Lumora.Icons = [Icon16={Extension.Contents("Lumora.png")}, Icon32={Extension.Contents("Lumora.png")}];
