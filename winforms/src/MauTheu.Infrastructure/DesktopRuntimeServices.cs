using MauTheu.Application;

namespace MauTheu.Infrastructure;

public sealed class DesktopRuntimeServices : IAsyncDisposable, IDisposable
{
    public DesktopRuntimeServices(string runnerDirectory, string? pythonExecutable = null)
        : this(new PythonWorkerOptions(runnerDirectory, pythonExecutable))
    {
    }

    public DesktopRuntimeServices(PythonWorkerOptions options)
    {
        ArgumentNullException.ThrowIfNull(options);
        Worker = new PersistentPythonWorker(options);

        var previewEngine = new PersistentPythonPreviewEngine(Worker);
        PreviewEngine = previewEngine;
        ArtworkPreviewEngine = previewEngine;
        PreviewService = new PreviewService(previewEngine);

        var drawingEngine = new PersistentPythonDrawingEngine(Worker);
        DrawingEngine = drawingEngine;
        PesExportEngine = drawingEngine;
        DrawingService = new DrawingService(drawingEngine);

        EmbroideryCodec = new PersistentPythonEmbroideryCodec(Worker);
        ProjectStore = new ZipEmbroideryProjectStore();
        DocumentService = new EmbroideryDocumentService(EmbroideryCodec, ProjectStore);
        ObjectStitchTapeService = new ObjectStitchTapeService(PesExportEngine, EmbroideryCodec);
        ExternalTransfer = new WindowsEmbroideryTransferAdapter();
    }

    public PersistentPythonWorker Worker { get; }
    public IPreviewEngine PreviewEngine { get; }
    public IArtworkPreviewEngine ArtworkPreviewEngine { get; }
    public PreviewService PreviewService { get; }
    public IDrawingEngine DrawingEngine { get; }
    public IPesExportEngine PesExportEngine { get; }
    public DrawingService DrawingService { get; }
    public IEmbroideryFileCodec EmbroideryCodec { get; }
    public IEmbroideryProjectStore ProjectStore { get; }
    public EmbroideryDocumentService DocumentService { get; }
    public IObjectStitchTapeService ObjectStitchTapeService { get; }
    public IExternalEmbroideryTransfer ExternalTransfer { get; }

    public Task WarmUpAsync(CancellationToken cancellationToken = default) =>
        Worker.WarmUpAsync(cancellationToken);

    public ValueTask DisposeAsync() => Worker.DisposeAsync();

    public void Dispose() => Worker.Dispose();
}
