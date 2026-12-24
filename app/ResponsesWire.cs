using System.Text.Json;

// Pure Responses API wire adapter: no network, credentials, filesystem, storage, or action surface.
// BuildImage accepts ONLY bytes already normalized, reviewed and validated by the calling adapter.
// SendJsonAsync owns the transport/JSON-size cap; the caller owns secret-echo checks and cancellation.
internal static class ResponsesWire
{
    internal sealed record Draft(string Kind, string Text);
    private const int TaskMax=240, TextMax=8000, ImageMax=1<<20;
    private static bool GoodText(string? s, int max)
    {
        if (string.IsNullOrWhiteSpace(s) || s.Length>max) return false;
        for(int i=0;i<s.Length;i++) {
            var c=s[i];
            if(char.IsHighSurrogate(c)) {if(++i>=s.Length || !char.IsLowSurrogate(s[i]))return false;}
            else if(char.IsLowSurrogate(c) || char.IsControl(c) && c is not ('\t' or '\n' or '\r'))return false;
        }
        return true;
    }
    private static void Require(bool ok){if(!ok)throw new ArgumentException("Invalid Responses wire input.");}
    private static void CheckHeader(string model,string instructions,string task)
    {
        Require(GoodText(model,160) && char.IsAsciiLetterOrDigit(model[0]) && !model.Contains("..",StringComparison.Ordinal) &&
            model.All(c=>char.IsAsciiLetterOrDigit(c)||c is '.' or '-' or '_' or ':' or '/') &&
            !model.StartsWith("sk-",StringComparison.OrdinalIgnoreCase)&&!model.StartsWith("ghp_",StringComparison.OrdinalIgnoreCase));
        Require(GoodText(instructions,8192)&&GoodText(task,TaskMax));
    }
    private static byte[] Body(string model,string instructions,object[] parts)=>JsonSerializer.SerializeToUtf8Bytes(new {
        model,instructions,input=new[]{new{role="user",content=parts}},stream=false,store=false,max_output_tokens=2400 });
    internal static byte[] BuildText(string model,string instructions,string task,string source)
    {
        CheckHeader(model,instructions,task);Require(GoodText(source,TextMax));
        return Body(model,instructions,[new{type="input_text",text=JsonSerializer.Serialize(new{task,text=source})}]);
    }
    internal static byte[] BuildImage(string model,string instructions,string task,string mime,ReadOnlyMemory<byte> reviewed)
    {
        CheckHeader(model,instructions,task); Require((mime is "image/png" or "image/jpeg") && reviewed.Length is >0 and <=ImageMax);
        return Body(model,instructions,[new{type="input_text",text=task},
            new{type="input_image",image_url="data:"+mime+";base64,"+Convert.ToBase64String(reviewed.Span),detail="auto"}]);
    }
    private static bool IsUniqueObject(JsonElement e)
    {
        if(e.ValueKind!=JsonValueKind.Object)return false;
        var keys=new HashSet<string>(StringComparer.Ordinal);
        foreach(var f in e.EnumerateObject())if(!keys.Add(f.Name))return false;
        return true;
    }
    private static bool IsString(JsonElement e,string property,string expected)=>
        e.TryGetProperty(property,out var v)&&v.ValueKind==JsonValueKind.String&&v.ValueEquals(expected);
    private static bool NullOrAbsent(JsonElement e,string p)=>!e.TryGetProperty(p,out var v)||v.ValueKind==JsonValueKind.Null;
    private static bool EmptyArrayOrAbsent(JsonElement e,string p)=>!e.TryGetProperty(p,out var v)||(v.ValueKind==JsonValueKind.Array&&v.GetArrayLength()==0);
    private static bool Plain(JsonElement e)=>NullOrAbsent(e,"refusal")&&NullOrAbsent(e,"tool_calls")&&NullOrAbsent(e,"function_call");
    private static bool KnownKind(string? s)=>s is "summary" or "rewrite" or "checklist" or "dedupe";
    internal static bool TryReadDraft(JsonElement root,string task,out Draft? result)
    {
        result=null;
        try {
            if(!GoodText(task,TaskMax)||!IsUniqueObject(root)||!IsString(root,"object","response")||!IsString(root,"status","completed")||
                !NullOrAbsent(root,"error")||!NullOrAbsent(root,"incomplete_details")||!EmptyArrayOrAbsent(root,"tools")||!Plain(root)||
                !root.TryGetProperty("output",out var output)||output.ValueKind!=JsonValueKind.Array)return false;
            string? raw=null;
            foreach(var item in output.EnumerateArray()){
                // The wire output is a discriminated union: never concatenate all text, use SDK output_text
                // or take the first item. Reasoning may precede the answer; never read/return its content.
                if(!IsUniqueObject(item)||raw!=null||!Plain(item))return false;
                if(IsString(item,"type","reasoning")){
                    if(item.TryGetProperty("status",out _)&&!IsString(item,"status","completed"))return false;
                    continue;
                }
                if(!IsString(item,"type","message")||!IsString(item,"role","assistant")||!IsString(item,"status","completed")||
                    (item.TryGetProperty("phase",out _)&&!IsString(item,"phase","final_answer"))||
                    !item.TryGetProperty("content",out var parts)||parts.ValueKind!=JsonValueKind.Array||parts.GetArrayLength()!=1)return false;
                var part=parts[0];
                if(!IsUniqueObject(part)||!Plain(part)||!IsString(part,"type","output_text")||!EmptyArrayOrAbsent(part,"annotations")||
                    !part.TryGetProperty("text",out var t)||t.ValueKind!=JsonValueKind.String)return false;
                raw=t.GetString();
            }
            if(raw is null||raw.Length>98304)return false;
            using var inner=JsonDocument.Parse(raw,new JsonDocumentOptions{MaxDepth=2});
            var obj=inner.RootElement;
            if(!IsUniqueObject(obj))return false;
            string? kind=null,text=null;
            foreach(var field in obj.EnumerateObject()){
                if(field.Value.ValueKind!=JsonValueKind.String)return false;
                if(field.NameEquals("kind"))kind=field.Value.GetString();
                else if(field.NameEquals("text"))text=field.Value.GetString();else return false;
            }
            if(!KnownKind(kind)||KnownKind(task)&&kind!=task||!GoodText(text,TextMax))return false;
            result=new(kind!,text!);return true;
        } catch(Exception ex) when (ex is JsonException or InvalidOperationException or ArgumentException){return false;}
    }
}
