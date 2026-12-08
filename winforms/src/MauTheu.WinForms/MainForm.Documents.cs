using System.Globalization;
using MauTheu.Application;
using MauTheu.Domain;

namespace MauTheu.WinForms;

internal sealed partial class MainForm
{
    private readonly EmbroideryDocumentService documents;
    private readonly ToolStripMenuItem fileMenu = new();
    private readonly ToolStripMenuItem openDocument = new();
    private readonly ToolStripMenuItem saveObjectProject = new();
    private readonly ToolStripMenuItem exportObjectOutline = new();
    private readonly ToolStripMenuItem openGeneratedStitches = new();
    private CancellationTokenSource? projectOperation;
    private EmbroideryDocument? objectProject;
    private string? projectAssetsDirectory;

    private void ConfigureDocumentMenu()
    {
        openDocument.ShortcutKeys = Keys.Control | Keys.O;
        saveObjectProject.ShortcutKeys = Keys.Control | Keys.Shift | Keys.S;
        openDocument.Click += async (_, _) => await OpenDocumentAsync();
        saveObjectProject.Click += async (_, _) => await SaveObjectProjectAsync();
        exportObjectOutline.Click += async (_, _) => await ExportObjectOutlineAsync();
        openGeneratedStitches.Click += async (_, _) => await OpenGeneratedStitchesAsync();
        var wilcom = new ToolStripMenuItem { Name = "WilcomHandoff" };
        wilcom.Click += (_, _) => MessageBox.Show(this, Ui.Text("WilcomHandoffText"), Ui.Text("WilcomHandoff"));
        fileMenu.DropDownItems.AddRange([openDocument, saveObjectProject, openGeneratedStitches, exportObjectOutline, wilcom]);
        menu.Items.Add(fileMenu);
    }

    private void TranslateDocumentMenu()
    {
        fileMenu.Text = Ui.Text("FileMenu");
        openDocument.Text = Ui.Text("OpenDocument");
        saveObjectProject.Text = Ui.Text("SaveProjectDocument");
        exportObjectOutline.Text = Ui.Text("ExportOutlineDocument");
        openGeneratedStitches.Text = Ui.Text("OpenGeneratedStitches");
        fileMenu.DropDownItems["WilcomHandoff"]!.Text = Ui.Text("WilcomHandoff");
    }

    private async Task OpenDocumentAsync()
    {
        string machine = MachineDocumentForm.FormatPattern(writable: false);
        using var dialog = new OpenFileDialog
        {
            CheckFileExists = true, Title = Ui.Caption("OpenDocument"),
            Filter = $"{Ui.Text("SupportedDocuments")}|*.mtheu;*.emb;{machine};{FormatCapabilities.ArtworkPattern}"
                + $"|{Ui.Text("DialogFilter")}|{FormatCapabilities.ArtworkPattern}"
        };
        if (dialog.ShowDialog(this) != DialogResult.OK) return;
        await WithDocumentOperationAsync(async token =>
        {
            SourceFormat format = FormatCapabilities.FromPath(dialog.FileName);
            if (format is SourceFormat.Image or SourceFormat.Svg)
            {
                ClearObjectProject();
                await LoadSourceArtworkAsync(dialog.FileName);
                return;
            }
            if (!FormatCapabilities.For(format).CanRead)
            {
                MessageBox.Show(this, Ui.Text("WilcomHandoffText"), Ui.Text("WilcomHandoff"));
                return;
            }
            EmbroideryDocument document = await documents.OpenAsync(dialog.FileName, token);
            token.ThrowIfCancellationRequested();
            if (document.Capabilities.CanEditRegionParams)
                await RestoreObjectProjectAsync(dialog.FileName, document, token);
            else
            {
                using var editor = new MachineDocumentForm(document, documents);
                editor.ShowDialog(this);
            }
        });
    }

    private async Task RestoreObjectProjectAsync(string path, EmbroideryDocument document, CancellationToken token)
    {
        EmbroideryPlan plan = document.ObjectPlan!;
        ObjectProjectSettings configuration = document.Settings ?? new(Math.Clamp((decimal)plan.WidthMm, 1, 400));
        string? temp = null;
        try
        {
            string? sourcePath = null;
            if (document.Artwork is { } asset)
            {
                temp = Directory.CreateTempSubdirectory("mautheu-project-").FullName;
                sourcePath = Path.Combine(temp, "original" + Path.GetExtension(asset.FileName));
                await File.WriteAllBytesAsync(sourcePath, asset.Bytes, token);
            }
            token.ThrowIfCancellationRequested();
            ClearObjectProject();
            projectAssetsDirectory = temp;
            temp = null;
            setup.RestoreSettings(configuration);
            if (sourcePath is not null)
                await LoadSourceArtworkAsync(sourcePath);
            else
            {
                sourceLoad?.Cancel();
                sourceLoad = null;
                artworkPath = null;
                artworkFailure = analysisFailure = null;
                setup.SetArtwork(null);
                preview.ResetArtwork();
                selectedArtworkMessage = "EmptyCanvas";
            }
            token.ThrowIfCancellationRequested();
            objectProject = document;
            regionSettings.Clear();
            foreach (var edit in document.RegionSettings) regionSettings.Add(edit.Key, edit.Value);
            var request = new PreviewRequest(sourcePath ?? (path + ".svg"), configuration.Target, configuration.WidthMm,
                configuration.StitchOverride, configuration.AngleOverride, configuration.Fabric);
            originalDrawing = new(request, plan);
            EmbroideryPlan effective = plan.ApplyRegionSettings(regionSettings);
            reviewedDrawing = new(request, ApplyLayerVisibility(effective, document.Layers));
            setup.SetArtwork(sourcePath is null ? null : document.Artwork!.FileName);
            preview.SetPlan(reviewedDrawing.Plan);
            regions.SetPlan(reviewedDrawing.Plan, request.Software, request.Fabric);
            statusKey = "AnalysisComplete";
        }
        finally { DeleteProjectAssets(temp); }
    }

    private async Task SaveObjectProjectAsync()
    {
        if (originalDrawing is not { } original || reviewedDrawing is null) return;
        using SaveFileDialog dialog = MachineDocumentForm.ProjectDialog(objectProject?.Name ?? Path.GetFileNameWithoutExtension(artworkPath));
        if (dialog.ShowDialog(this) != DialogResult.OK) return;
        await WithDocumentOperationAsync(async token =>
        {
            ProjectArtwork? artwork = objectProject?.Artwork;
            if (artwork is null && artworkPath is { } source)
            {
                await using FileStream input = File.OpenRead(source);
                if (input.Length is <= 0 or > 128 * 1024 * 1024)
                    throw new InvalidDataException(Ui.Text("ArtworkSizeLimit"));
                byte[] data = new byte[(int)input.Length];
                await input.ReadExactlyAsync(data, token);
                artwork = new(Path.GetFileName(source), data);
            }
            PreviewRequest current = original.Request;
            var project = (objectProject ?? new EmbroideryDocument(DocumentMode.ParametricObject,
                artwork is null ? SourceFormat.Mtheu : FormatCapabilities.FromPath(artwork.FileName))) with
            {
                Name = Path.GetFileNameWithoutExtension(dialog.FileName), ObjectPlan = original.Plan, Artwork = artwork,
                Settings = new(current.WidthMm, current.Software, current.Fabric, current.StitchOverride, current.AngleOverride),
                Layers = objectProject?.Layers is { Count: > 0 } layers ? layers : original.Plan.Regions.Select(region => new ObjectLayer(region.Region)).ToArray(),
                RegionSettings = new Dictionary<int, StitchSettings>(regionSettings)
            };
            await documents.SaveProjectAsync(project, dialog.FileName, overwrite: File.Exists(dialog.FileName), token);
            objectProject = project;
        });
    }

    private async Task ExportObjectOutlineAsync()
    {
        if (reviewedDrawing is not { } review) return;
        using var dialog = new SaveFileDialog
        {
            Filter = "SVG (*.svg)|*.svg", DefaultExt = "svg", FileName = objectProject?.Name ?? Path.GetFileNameWithoutExtension(artworkPath),
            OverwritePrompt = true, AddExtension = true
        };
        if (dialog.ShowDialog(this) != DialogResult.OK) return;
        string? output = dialog.FileName;
        if (output is null || !string.Equals(Path.GetExtension(output), ".svg", StringComparison.OrdinalIgnoreCase))
        {
            MessageBox.Show(this, Ui.Text("ExportPeExtension"), Text);
            return;
        }
        if (artworkPath is not null && string.Equals(Path.GetFullPath(artworkPath), Path.GetFullPath(output), StringComparison.OrdinalIgnoreCase))
        {
            MessageBox.Show(this, Ui.Text("PickNewOutput"), Text);
            return;
        }
        await ExportPeOutlinesAsync(review.Request, output, File.Exists(output));
    }

    private async Task OpenGeneratedStitchesAsync()
    {
        if (reviewedDrawing is not { } review) return;
        await WithDocumentOperationAsync(async token =>
        {
            DrawIssue issue = DrawingService.CheckPlan(review, review.Request, forTransfer: true);
            if (issue != DrawIssue.None) throw new InvalidDataException(Ui.Text("DrawIssue" + issue));
            string temporary = Directory.CreateTempSubdirectory("mautheu-stitches-").FullName;
            try
            {
                string file = Path.Combine(temporary, "pattern.pes");
                PesExportOutcome outcome = await PesExportWorkflow.ExportReviewedAsync(
                    drawingEngine, review, file, ConfirmPartialPesExport, token);
                token.ThrowIfCancellationRequested();
                DrawUpdate result = outcome.Update;
                if (result.Stage != DrawStage.Completed || !File.Exists(file))
                {
                    DrawIssue failedIssue = result.Issue == DrawIssue.None ? DrawIssue.AutomationFailed : result.Issue;
                    string message = Ui.Text("DrawIssue" + failedIssue);
                    string details = PesDiagnosticFormatting.FormatFailureDetails(result, Ui.Text, CultureInfo.CurrentUICulture);
                    if (!string.IsNullOrEmpty(details))
                        message = $"{message}{Environment.NewLine}{details}";
                    throw new IOException(message);
                }
                string notice = PesDiagnosticFormatting.FormatCompletedNotice(
                    result, outcome.PartialExportConfirmed, Ui.Text, CultureInfo.CurrentUICulture);
                if (!string.IsNullOrEmpty(notice))
                {
                    MessageBox.Show(this, notice, Text, MessageBoxButtons.OK,
                        outcome.PartialExportConfirmed ? MessageBoxIcon.Warning : MessageBoxIcon.Information);
                }
                EmbroideryDocument generated = await documents.OpenAsync(file, token);
                generated = generated with { Name = objectProject?.Name ?? Path.GetFileNameWithoutExtension(artworkPath) ?? "pattern" };
                using var editor = new MachineDocumentForm(generated, documents);
                editor.ShowDialog(this);
            }
            finally { DeleteProjectAssets(temporary); }
        });
    }

    private async Task WithDocumentOperationAsync(Func<CancellationToken, Task> action)
    {
        if (closing || projectOperation is not null || analysis is not null || pesOperation is not null) return;
        using CancellationTokenSource operation = new(TimeSpan.FromMinutes(2));
        projectOperation = operation;
        setup.Enabled = false;
        UpdateControls();
        try { await action(operation.Token); }
        catch (OperationCanceledException) when (operation.IsCancellationRequested)
        {
            if (!closing) MessageBox.Show(this, Ui.Text("AnalysisTimeout"), Text);
        }
        catch (Exception error) when (error is IOException or InvalidDataException or ArgumentException
                                      or UnauthorizedAccessException or NotSupportedException)
        {
            if (!closing) MessageBox.Show(this, error.Message, Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }
        finally
        {
            projectOperation = null;
            if (!closing)
            {
                setup.Enabled = true;
                UpdateControls();
                UpdateFeedback();
            }
        }
    }

    private EmbroideryPlan ApplyProjectLayers(EmbroideryPlan plan) => ApplyLayerVisibility(plan, objectProject?.Layers ?? []);

    private static EmbroideryPlan ApplyLayerVisibility(EmbroideryPlan plan, IReadOnlyList<ObjectLayer> layers)
    {
        if (layers.Count == 0) return plan;
        var order = layers.Select((layer, index) => (layer.Region, index)).ToDictionary(pair => pair.Region, pair => pair.index);
        var hidden = layers.Where(layer => !layer.Visible).Select(layer => layer.Region).ToHashSet();
        return plan with
        {
            Shapes = plan.Shapes.Where(shape => !hidden.Contains(shape.Region)).OrderBy(shape => order.GetValueOrDefault(shape.Region, int.MaxValue)).ToArray(),
            Regions = plan.Regions.Where(region => !hidden.Contains(region.Region)).OrderBy(region => order.GetValueOrDefault(region.Region, int.MaxValue)).ToArray()
        };
    }

    private void ClearObjectProject()
    {
        objectProject = null;
        DeleteProjectAssets(projectAssetsDirectory);
        projectAssetsDirectory = null;
    }

    private static void DeleteProjectAssets(string? path)
    {
        if (path is null) return;
        try { Directory.Delete(path, recursive: true); }
        catch (IOException error) { System.Diagnostics.Trace.TraceWarning(error.Message); }
        catch (UnauthorizedAccessException error) { System.Diagnostics.Trace.TraceWarning(error.Message); }
    }
}
