// Host tests use the actual firmware queue and uploader with simulated flash, events and HTTP.
using MeteoStanice;
using Flash = MeteoStanice.NanoRawSamplePersistentQueue;

var directory = Directory.CreateTempSubdirectory("meteo-queue-");
var path = Path.Combine(directory.FullName, "queue");
var events = new NanoDeviceEventService();
var http = new NanoUploadClient();
var ram = new NanoRawSampleQueue(60);
Flash Open(int capacity = 8) => new(capacity, events, "test", path);
NanoRawSample Sample(int n)
{
    var t = new DateTime(2026,12,30,10,0,0,DateTimeKind.Utc).AddSeconds(10*n);
    return new NanoRawSample { SequenceNumber=NanoRawSampleBuilder.SequenceFromUtc(t), SampledAt=t, Pm25=n, HasSps30=true };
}
void Add(Flash q, int first, int n)
{
    var samples = Enumerable.Range(first,n).Select(Sample).ToArray();
    if (q.EnqueueBatch(samples,n)!=n) throw new Exception("enqueue");
}
void Check(bool ok,string name)
{
    if(!ok) throw new Exception(name);
    Console.WriteLine("OK "+name);
}
void Truncate(int length)
{
    using var f=File.OpenWrite(path);
    f.SetLength(length);
}
void Reset()
{
    File.Delete(path);
    events.Messages.Clear();
    http.Sent.Clear();
    ram=new NanoRawSampleQueue(60);
}
try
{
    var bytes = Enumerable.Range(0,96).Select(i=>(byte)i).ToArray();
    var buffer = new byte[96];
    Check(Flash.ReadFully(new FragmentedStream(bytes),buffer) && bytes.SequenceEqual(buffer),"fragmented reads");
    Check(!Flash.ReadFully(new FragmentedStream(bytes[..94]),buffer),"short record");

    var q=Open();
    Add(q,1,6);
    Truncate(24+4*96+35);
    var upload=new NanoRawSampleUploadService(ram,Open(),http);
    http.Success=false;
    Check(upload.TryUploadPending(6)==0 && Open().Count==6,"failed HTTP keeps prefix");
    http.Success=true;
    Check(upload.TryUploadPending(6)==4 && http.Sent.SequenceEqual(new[]{1,2,3,4}),"recover complete prefix");
    ram.Enqueue(Sample(7));
    Check(upload.TryUploadPending(6)==1 && http.Sent.Last()==7 && Open().Count==0 && Open().DroppedCount==2 && events.Messages.Count==1,"EOF recovery and live RAM");
    Reset();

    q=Open();
    Add(q,1,8);
    q.RemoveOldest(6);
    Add(q,9,4);
    Truncate(24+6*96+8);
    upload=new NanoRawSampleUploadService(ram,Open(),http);
    upload.TryUploadPending(6);
    Check(Open().Count==4 && Open().DroppedCount==2,"preserve wrapped suffix on reboot");
    Check(upload.TryUploadPending(6)==4 && http.Sent.SequenceEqual(new[]{9,10,11,12}),"deliver wrapped records");
    Reset();

    q=Open();
    Add(q,1,4);
    using(var file=File.OpenWrite(path)){file.Position=24;file.Write(new byte[8]);}
    var before=File.ReadAllBytes(path);
    ram.Enqueue(Sample(9));
    upload=new NanoRawSampleUploadService(ram,Open(),http);
    Check(upload.TryUploadPending(6)==1 && http.Sent.Single()==9 && before.SequenceEqual(File.ReadAllBytes(path)),"no deletion on inconsistent record, live fallback");
    ram.Enqueue(Sample(10));
    Check(upload.TryUploadPending(6)==1 && events.Messages.Count==1,"do not flood event queue");
    Truncate(12);
    before=File.ReadAllBytes(path);
    q=Open();
    Check(q.EnqueueBatch(new[]{Sample(1)},1)==0 && before.SequenceEqual(File.ReadAllBytes(path)),"do not recreate damaged header");
    Reset();

    q=Open();
    Add(q,1,8);
    for(int i=9;i<=14;i++)ram.Enqueue(Sample(i));
    upload=new NanoRawSampleUploadService(ram,q,http);
    for(int i=0;i<5;i++)upload.TryUploadPending(6);
    Check(http.Sent.SequenceEqual(Enumerable.Range(1,14)) && q.DroppedCount==0,"full queue does not shift pending batch");
    Reset();

    q=Open(4320);
    Add(q,1,1282);
    upload=new NanoRawSampleUploadService(ram,Open(4320),http);
    for (int i=0;i<220 && upload.PendingCount>0;i++) upload.TryUploadPending(6);
    Check(http.Sent.SequenceEqual(Enumerable.Range(1,1282)) && Open(4320).Count==0,"1282 samples, no loss or duplicates");
    Reset();
    q=Open(4320);
    Add(q,1,4320);
    q.RemoveOldest(4120);
    Add(q,4321,1082);
    // 1,282 queued positions. Four complete records before a torn write, then EOF.
    Truncate(24+4124*96+40);
    upload=new NanoRawSampleUploadService(ram,Open(4320),http);
    for(int i=0;i<230 && upload.PendingCount>0;i++) upload.TryUploadPending(6);
    Check(http.Sent.SequenceEqual(Enumerable.Range(4121,4).Concat(Enumerable.Range(4321,1082))) &&
        Open(4320).DroppedCount==196 && Open(4320).Count==0 && events.Messages.Count==1,
        "1282 positions, truncated ring: recover 1086 complete samples, account for 196 missing");
    Reset();
    q=Open();
    Add(q,1,4);
    before=File.ReadAllBytes(path);
    ram.Enqueue(Sample(6));
    upload=new NanoRawSampleUploadService(ram,q,http);
    using(var locked=File.Open(path,FileMode.Open,FileAccess.ReadWrite,FileShare.None))
        Check(upload.TryUploadPending(6)==1 && http.Sent.Single()==6 && q.Count==4 && q.DroppedCount==0,"live traffic during flash I/O failure");
    Check(before.SequenceEqual(File.ReadAllBytes(path)) && upload.TryUploadPending(6)==4 &&
        http.Sent.SequenceEqual(new[]{6,1,2,3,4}),"transient I/O fault preserves old records and retries");
}
finally { File.Delete(path); directory.Delete(); }

sealed class FragmentedStream(byte[] source) : MemoryStream(source)
{
    public override int Read(byte[] data,int pos,int size) => base.Read(data,pos,Math.Min(7,size));
}
namespace MeteoStanice
{
    public class NanoPowerState { public bool BatteryActive,BatteryLow,HasBatteryVoltage; public double BatteryVoltage; }
    public class NanoDeviceEventService
    {
        public List<string> Messages = new();
        public bool ReportTransition(string station,DeviceEventSeverity severity,DeviceEventCategory cat,DeviceEventCode code,string component,string message)
        {
            if(cat!=DeviceEventCategory.Storage || code!=DeviceEventCode.LocalRecordCorrupted) throw new Exception("diagnostic");
            Messages.Add(message);
            return true;
        }
    }
    public class NanoUploadClient
    {
        public List<int> Sent = new();
        public bool Success=true;
        public bool LastUploadRejected=>false;
        public int LastHttpStatusCode=>Success?200:503;
        public void SetQueueDiagnostics(int a,int b,int c,int d) { }
        public bool UploadSamples(NanoRawSample[] samples,int n)
        {
            if(Success) Sent.AddRange(samples.Take(n).Select(s=>(int)s.Pm25));
            return Success;
        }
    }
}
