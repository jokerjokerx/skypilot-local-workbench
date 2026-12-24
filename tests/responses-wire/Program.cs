using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text;
var tests = new List<(string Name, Action Run)>();
void T(string n, Action f) => tests.Add((n,f));
void A(bool b){if(!b)throw new Exception("assertion failed");}
void Throws(Action f){try{f();}catch(ArgumentException){return;}throw new Exception("expected invalid input");}
string J(object o) => JsonSerializer.Serialize(o);
JsonObject Envelope(string? custom=null){
    var s=custom??J(new{kind="summary",text="合同😀\r\n第二行"});
    return new JsonObject{["object"]="response",["status"]="completed",["output"]=new JsonArray(new JsonObject{["type"]="message",["role"]="assistant",["status"]="completed",["content"]=new JsonArray(new JsonObject{["type"]="output_text",["text"]=s,["annotations"]=new JsonArray()})})};
}
JsonObject M(JsonObject r)=>(JsonObject)r["output"]![0]!;
JsonObject P(JsonObject r)=>(JsonObject)M(r)["content"]![0]!;
bool Ok(JsonNode root,string task="summary"){
    using var d=JsonDocument.Parse(root.ToJsonString());return ResponsesWire.TryReadDraft(d.RootElement,task,out _);
}
bool OkRaw(string json){
    using var d=JsonDocument.Parse(json);return ResponsesWire.TryReadDraft(d.RootElement,"summary",out _);
}
void F(string n, Action<JsonObject> mutate){T(n,()=>{var r=Envelope();mutate(r);A(!Ok(r));});}
string[] Keys(JsonElement o)=>o.EnumerateObject().Select(x=>x.Name).Order().ToArray();
string taskText="摘要😀\n不要删行尾";string mixed="  今日：\r\n样本 \"A\" e\u0301\n";
T("stateless request contract and verbatim reviewed data",()=>{
 using var d=JsonDocument.Parse(ResponsesWire.BuildText("relay/mock","fixed instructions",taskText,mixed));var r=d.RootElement;
 A(Keys(r).SequenceEqual(new[]{"input","instructions","max_output_tokens","model","store","stream"}));
 A(!r.GetProperty("store").GetBoolean()&&!r.GetProperty("stream").GetBoolean()&&r.GetProperty("max_output_tokens").GetInt32()==2400);
 A(r.GetProperty("model").GetString()=="relay/mock"&&r.GetProperty("instructions").GetString()=="fixed instructions");
 var u=r.GetProperty("input");A(u.GetArrayLength()==1&&u[0].GetProperty("role").GetString()=="user");
 var a=u[0].GetProperty("content");A(a.GetArrayLength()==1&&a[0].GetProperty("type").GetString()=="input_text");
 using var nested=JsonDocument.Parse(a[0].GetProperty("text").GetString()!);
 A(Keys(nested.RootElement).SequenceEqual(new[]{"task","text"})&&nested.RootElement.GetProperty("task").GetString()==taskText&&nested.RootElement.GetProperty("text").GetString()==mixed);
});
foreach (var mime in new[]{"image/png","image/jpeg"})T("final reviewed bytes not original "+mime,()=>{
 // Real 12x9 synthetic PNG/JPEG before and after a solid block; no personal pixels.
 byte[] before=Convert.FromBase64String(mime=="image/png"?"iVBORw0KGgoAAAANSUhEUgAAAAwAAAAJCAIAAACJ2loDAAAAK0lEQVR4nGM8K+DNgAoUX2xBE2FiIAKwYAopN4iRY9JgVITFd3cbXqGJAACBuAX7PabG8QAAAABJRU5ErkJggg==":"/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAAJAAwDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDmNN1K70i/ivrGXyrmLOx9obGQQeCCOhNb/wDwsjxZ/wBBb/yXi/8AiaX4cf8AI/aZ/wBtf/RT177WM6M5u8ZWPT4poznjIuMre6vzZ//Z");
 byte[] reviewed=Convert.FromBase64String(mime=="image/png"?"iVBORw0KGgoAAAANSUhEUgAAAAwAAAAJCAIAAACJ2loDAAAARklEQVR4nGM8K+DNgAoUX2xBE2FB5hh/2MrAwMDAwQgXeffjP7oiTKDcIMbAwMCEXxEE0FkRI2YQuGScQhPB4ru7Da/QRAAqxA1gYbkieAAAAABJRU5ErkJggg==":"/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAAJAAwDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDzbW7rVrO4s7jSJ72CZN+ZLR3VhkAdV56E/rXW+HfiB4wtNCtoJdXuWdd2TcxrJJyxPLOCx/E9MVq/Dj/kftM/7a/+inr32onTlNWjKx6XE1CTxXuytdJ/mrfhc//Z");
 A(!before.AsSpan().SequenceEqual(reviewed));
 using var d=JsonDocument.Parse(ResponsesWire.BuildImage("model","fixed",taskText,mime,reviewed));var r=d.RootElement;
 A(Keys(r).SequenceEqual(new[]{"input","instructions","max_output_tokens","model","store","stream"}));
 var c=r.GetProperty("input")[0].GetProperty("content");A(c.GetArrayLength()==2&&c[0].GetProperty("type").GetString()=="input_text"&&c[0].GetProperty("text").GetString()==taskText);
 A(Keys(c[1]).SequenceEqual(new[]{"detail","image_url","type"})&&c[1].GetProperty("type").GetString()=="input_image"&&c[1].GetProperty("detail").GetString()=="auto");
 var u=c[1].GetProperty("image_url").GetString()!;A(u=="data:"+mime+";base64,"+Convert.ToBase64String(reviewed)&&!u.Contains(Convert.ToBase64String(before),StringComparison.Ordinal));
});
T("single successful final draft",()=>{using var d=JsonDocument.Parse(Envelope().ToJsonString());A(ResponsesWire.TryReadDraft(d.RootElement,"summary",out var x)&&x!.Kind=="summary"&&x.Text=="合同😀\r\n第二行");});
T("valid typed opaque reasoning before final",()=>{var r=Envelope();((JsonArray)r["output"]!).Insert(0,new JsonObject{["type"]="reasoning",["summary"]=new JsonArray(),["encrypted_content"]="fixture-opaque"});M(r);// first node is now reasoning
 ((JsonObject)r["output"]![1]!)["phase"]="final_answer";A(Ok(r));});
T("standard usage ignored and never included in draft",()=>{var r=Envelope();r["usage"]=new JsonObject{["total_tokens"]=12};r["error"]=null;r["incomplete_details"]=null;r["tools"]=new JsonArray();A(Ok(r));});
foreach(var st in new[]{"queued","in_progress","incomplete","failed","cancelled","Completed"})F("outer status "+st,r=>r["status"]=st);
F("final outer status missing",r=>r.Remove("status"));F("wrong object",r=>r["object"]="chat.completion");F("missing output",r=>r.Remove("output"));F("wrong array",r=>r["output"]=new JsonObject());
F("empty output",r=>r["output"]=new JsonArray());F("declared error",r=>r["error"]=new JsonObject());F("declared incomplete",r=>r["incomplete_details"]=new JsonObject{["reason"]="max_output_tokens"});
F("tool declarations not expected",r=>r["tools"]=new JsonArray(new JsonObject{["type"]="function"}));F("bad role",r=>M(r)["role"]="tool");F("message not completed",r=>M(r)["status"]="in_progress");F("message missing status",r=>M(r).Remove("status"));F("commentary cannot be draft",r=>M(r)["phase"]="commentary");F("unknown phase",r=>M(r)["phase"]="unknown");
foreach(var t in new[]{"function_call","function_call_output","mcp_call","custom_tool_call","web_search_call","image_generation_call","computer_call","unknown"})foreach(var after in new[]{false,true})
 F("reject mixed final and "+t+(after?" after":" before"),r=>{var arr=(JsonArray)r["output"]!;arr.Insert(after?1:0,new JsonObject{["type"]=t,["name"]="inert"});});
F("empty message",r=>M(r)["content"]=new JsonArray());F("two outputs",r=>((JsonArray)r["output"]!).Add(M(r).DeepClone()));F("two parts",r=>((JsonArray)M(r)["content"]!).Add(P(r).DeepClone()));F("refusal",r=>M(r)["content"]=new JsonArray(new JsonObject{["type"]="refusal",["refusal"]="fixture"}));
F("annotations not supported",r=>P(r)["annotations"]=new JsonArray(new JsonObject{["type"]="url_citation"}));F("part type mismatch",r=>P(r)["type"]="text");F("raw top-level output_text not enough",r=>{r.Remove("output");r["output_text"]="no";});
F("reasoning after final rejected",r=>((JsonArray)r["output"]!).Add(new JsonObject{["type"]="reasoning"}));
foreach(var s in new[]{"hi", "{", "{}", "{\"kind\":\"summary\",\"text\":\"k\",\"extra\":1}", "{\"kind\":\"summary\",\"kind\":\"rewrite\",\"text\":\"k\"}", "{\"kind\":\"summary\",\"text\":\"a\",\"text\":\"b\"}", "{\"kind\":\"summary\",\"text\":null}", "{\"kind\":\"action\",\"text\":\"k\"}", "{\"kind\":\"rewrite\",\"text\":\"k\"}", "{\"kind\":\"summary\",\"text\":\"\\uD800\"}"}){var raw=s;T("invalid inner "+tests.Count,()=>A(!Ok(Envelope(raw))));}
foreach(var v in new[]{"", "  ",new string('x',8001),new string('x',7999)+"😀","bad\u0001"}){var text=v;T("invalid UTF16 size/control "+tests.Count,()=>A(!Ok(Envelope(J(new{kind="summary",text})))));}
T("exact 8000 UTF16",()=>A(Ok(Envelope(J(new{kind="summary",text=new string('x',7998)+"😀"})))));
T("natural task can return checklist inert text",()=>A(Ok(Envelope(J(new{kind="checklist",text="<a href='fixture'>草稿，不执行</a>"})),"整理待办")));
T("duplicate outer status",()=>{var v=Envelope().ToJsonString().Replace("\"status\":\"completed\"","\"status\":\"failed\",\"status\":\"completed\"",StringComparison.Ordinal);A(!OkRaw(v));});
T("duplicate part type",()=>{var v=Envelope().ToJsonString().Replace("\"type\":\"output_text\"","\"type\":\"refusal\",\"type\":\"output_text\"",StringComparison.Ordinal);A(!OkRaw(v));});
T("nondict root and null",()=>A(!OkRaw("null")&&!OkRaw("[]")));
T("invalid source length/unpaired never encoded",()=>{Throws(()=>ResponsesWire.BuildText("m","i","q",new string('a',8001)));Throws(()=>ResponsesWire.BuildText("m","i","q","x\uD800x"));});
T("invalid task and remote URL mime rejected",()=>{Throws(()=>ResponsesWire.BuildText("m","i",new string('x',241),"s"));Throws(()=>ResponsesWire.BuildImage("m","i","q","text/html",new byte[]{42}));});
T("empty and >1MiB reviewed bytes rejected",()=>{Throws(()=>ResponsesWire.BuildImage("m","i","q","image/png",Array.Empty<byte>()));Throws(()=>ResponsesWire.BuildImage("m","i","q","image/png",new byte[1048577]));});
F("reasoning alone cannot become answer",r=>r["output"]=new JsonArray(new JsonObject{["type"]="reasoning",["summary"]=new JsonArray()}));
F("incomplete reasoning metadata",r=>((JsonArray)r["output"]!).Insert(0,new JsonObject{["type"]="reasoning",["status"]="incomplete"}));
F("explicit null phase is not a declared final answer",r=>M(r)["phase"]=null);
F("chat-style tool fallback in otherwise valid message",r=>M(r)["tool_calls"]=new JsonArray(new JsonObject{["name"]="inert"}));
F("unknown malformed annotations are not citations",r=>P(r)["annotations"]="not-array");
T("unknown envelope metadata never used as answer",()=>{var r=Envelope();r["output_text"]="ignore this fixture";using var d=JsonDocument.Parse(r.ToJsonString());A(ResponsesWire.TryReadDraft(d.RootElement,"summary",out var x)&&x!.Text=="合同😀\r\n第二行");});
T("real parser rejects malformed outer JSON before wire adapter",()=>{try{using var doc=JsonDocument.Parse("{not-json",new JsonDocumentOptions{MaxDepth=12});}catch(JsonException){return;}throw new Exception("invalid envelope accepted");});
T("unpaired source long task reject before adding media",()=>{Throws(()=>ResponsesWire.BuildImage("m","i","x\uDFFF","image/jpeg",new byte[]{1}));Throws(()=>ResponsesWire.BuildText("m","i","q","ab\u0000"));});
int n=0;foreach(var (name,run) in tests){try{run();++n;}catch(Exception e){Console.WriteLine("FAIL "+name+": "+e.GetType().Name);}}Console.WriteLine($"{n}/{tests.Count} passed");return n==tests.Count?0:1;
