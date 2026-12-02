using MauTheu.Application;
using MauTheu.Infrastructure;

namespace MauTheu.WinForms;

internal static class Program
{
    [STAThread]
    private static void Main()
    {
        ApplicationConfiguration.Initialize();
        string runner = Path.Combine(AppContext.BaseDirectory, "runner");
        PreviewService preview = new(new PythonPreviewEngine(runner));
        System.Windows.Forms.Application.Run(new MainForm(preview));
    }
}
