using System.Globalization;
using System.Diagnostics;
using MauTheu.Application;
using MauTheu.Infrastructure;

namespace MauTheu.WinForms;

internal static class Program
{
    [STAThread]
    private static void Main()
    {
        string userData = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "MauTheu");
        LanguagePreference preference = new(Path.Combine(userData, "language.txt"));
        CultureInfo.CurrentUICulture = CultureInfo.DefaultThreadCurrentUICulture = preference.Load();
        ApplicationConfiguration.Initialize();
        string runner = Path.Combine(AppContext.BaseDirectory, "runner");
        PythonPreviewEngine engine = new(runner);
        PythonDrawingEngine drawing = new(runner);
        using TextWriterTraceListener? log = OpenPreviewLog(userData);
        if (log is not null)
        {
            Trace.Listeners.Add(log);
            Trace.AutoFlush = true;
        }
        var documents = new EmbroideryDocumentService(new PythonEmbroideryCodec(runner), new ZipEmbroideryProjectStore());
        try { System.Windows.Forms.Application.Run(new MainForm(new PreviewService(engine), engine, preference, drawing, documents)); }
        finally { if (log is not null) Trace.Listeners.Remove(log); }
    }

    private static TextWriterTraceListener? OpenPreviewLog(string userData)
    {
        try
        {
            Directory.CreateDirectory(userData);
            string path = Path.Combine(userData, "preview.log");
            FileInfo existing = new(path);
            FileMode mode = existing.Exists && existing.Length >= 256 * 1024 ? FileMode.Create : FileMode.Append;
            return new TextWriterTraceListener(new FileStream(path, mode, FileAccess.Write, FileShare.Read));
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            Trace.TraceError(error.ToString());
            return null;
        }
    }
}
