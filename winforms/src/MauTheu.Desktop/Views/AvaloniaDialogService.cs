using Avalonia;
using Avalonia.Controls;
using Avalonia.Layout;
using Avalonia.Media;
using Avalonia.Platform.Storage;
using Avalonia.Threading;
using MauTheu.Application;
using MauTheu.Desktop.Composition;
using MauTheu.Desktop.Localization;

namespace MauTheu.Desktop.Views;

public sealed class AvaloniaDialogService(Func<Window?> ownerProvider, LocalizationService loc) : IDesktopDialogService
{
    public async Task<string?> PickOpenFileAsync(string title, IReadOnlyList<FileFilterSpec> filters, CancellationToken cancellationToken)
    {
        return await Dispatcher.UIThread.InvokeAsync(async () =>
        {
            Window? owner = ownerProvider();
            if (owner?.StorageProvider is not { CanOpen: true } storage) return null;

            FilePickerOpenOptions options = new()
            {
                Title = title,
                AllowMultiple = false,
                FileTypeFilter = filters.Select(f => new FilePickerFileType(f.Name)
                {
                    Patterns = f.Patterns.ToArray()
                }).ToArray()
            };
            IReadOnlyList<IStorageFile> picked = await storage.OpenFilePickerAsync(options);
            return picked.FirstOrDefault()?.TryGetLocalPath();
        });
    }

    public async Task<string?> PickSaveFileAsync(string title, string suggestedFileName, string defaultExtension,
        IReadOnlyList<FileFilterSpec> filters, CancellationToken cancellationToken)
    {
        return await Dispatcher.UIThread.InvokeAsync(async () =>
        {
            Window? owner = ownerProvider();
            if (owner?.StorageProvider is not { CanSave: true } storage) return null;

            FilePickerSaveOptions options = new()
            {
                Title = title,
                SuggestedFileName = suggestedFileName,
                DefaultExtension = defaultExtension,
                ShowOverwritePrompt = true,
                FileTypeChoices = filters.Select(f => new FilePickerFileType(f.Name)
                {
                    Patterns = f.Patterns.ToArray()
                }).ToArray()
            };
            IStorageFile? picked = await storage.SaveFilePickerAsync(options);
            return picked?.TryGetLocalPath();
        });
    }

    public async Task<bool> ConfirmAsync(string title, string message, CancellationToken cancellationToken)
    {
        return await Dispatcher.UIThread.InvokeAsync(async () =>
        {
            Window? owner = ownerProvider();
            if (owner is null || !owner.IsVisible || cancellationToken.IsCancellationRequested)
                return false;

            bool approved = false;
            Window dialog = CreateModalWindow(title, 480, 240);
            Button yesButton = new() { Content = loc["DialogYes"], MinWidth = 96 };
            Button noButton = new() { Content = loc["DialogNo"], MinWidth = 96, IsDefault = true, IsCancel = true };

            yesButton.Click += (_, _) => { approved = true; dialog.Close(); };
            noButton.Click += (_, _) => { approved = false; dialog.Close(); };

            dialog.Content = BuildDialogLayout(message, [noButton, yesButton]);
            using CancellationTokenRegistration cancelReg = cancellationToken.Register(() =>
                Dispatcher.UIThread.Post(() => dialog.Close()));
            await dialog.ShowDialog(owner);
            return approved && !cancellationToken.IsCancellationRequested;
        });
    }

    public async Task ShowMessageAsync(string title, string message, CancellationToken cancellationToken)
    {
        await Dispatcher.UIThread.InvokeAsync(async () =>
        {
            Window? owner = ownerProvider();
            if (owner is null || !owner.IsVisible) return;

            Window dialog = CreateModalWindow(title, 480, 220);
            Button okButton = new() { Content = loc["DialogOk"], MinWidth = 96, IsDefault = true, IsCancel = true };
            okButton.Click += (_, _) => dialog.Close();
            dialog.Content = BuildDialogLayout(message, [okButton]);
            await dialog.ShowDialog(owner);
        });
    }

    public async Task<string?> PromptColorHexAsync(string title, string currentHex, CancellationToken cancellationToken)
    {
        return await Dispatcher.UIThread.InvokeAsync(async () =>
        {
            Window? owner = ownerProvider();
            if (owner is null || !owner.IsVisible) return null;

            string? result = null;
            Window dialog = CreateModalWindow(title, 360, 180);
            TextBox input = new() { Text = currentHex, Watermark = "#RRGGBB" };
            Button okButton = new() { Content = loc["DialogYes"], MinWidth = 88, IsDefault = true };
            Button cancelButton = new() { Content = loc["DialogNo"], MinWidth = 88, IsCancel = true };

            okButton.Click += (_, _) => { result = input.Text; dialog.Close(); };
            cancelButton.Click += (_, _) => { result = null; dialog.Close(); };

            StackPanel body = new() { Spacing = 10, Margin = new Thickness(16) };
            body.Children.Add(new TextBlock { Text = loc["HexColorPrompt"], TextWrapping = TextWrapping.Wrap });
            body.Children.Add(input);
            StackPanel buttons = new()
            {
                Orientation = Orientation.Horizontal,
                HorizontalAlignment = HorizontalAlignment.Right,
                Spacing = 8,
                Margin = new Thickness(0, 8, 0, 0)
            };
            buttons.Children.Add(cancelButton);
            buttons.Children.Add(okButton);
            body.Children.Add(buttons);
            dialog.Content = body;

            await dialog.ShowDialog(owner);
            return result;
        });
    }

    public async Task<ExternalEmbroideryWindow?> PickTransferWindowAsync(string title,
        IReadOnlyList<ExternalEmbroideryWindow> windows, CancellationToken cancellationToken)
    {
        return await Dispatcher.UIThread.InvokeAsync(async () =>
        {
            Window? owner = ownerProvider();
            if (owner is null || !owner.IsVisible) return null;

            ExternalEmbroideryWindow? chosen = null;
            Window dialog = CreateModalWindow(title, 480, 280);
            ListBox list = new()
            {
                ItemsSource = windows.Select(w => w.Title).ToArray(),
                SelectedIndex = windows.Count > 0 ? 0 : -1,
                MinHeight = 140
            };
            Button okButton = new() { Content = loc["DialogYes"], MinWidth = 88, IsDefault = true };
            Button cancelButton = new() { Content = loc["DialogNo"], MinWidth = 88, IsCancel = true };

            okButton.Click += (_, _) =>
            {
                if (list.SelectedIndex >= 0 && list.SelectedIndex < windows.Count)
                    chosen = windows[list.SelectedIndex];
                dialog.Close();
            };
            cancelButton.Click += (_, _) => { chosen = null; dialog.Close(); };

            StackPanel body = new() { Spacing = 10, Margin = new Thickness(16) };
            body.Children.Add(list);
            StackPanel buttons = new()
            {
                Orientation = Orientation.Horizontal,
                HorizontalAlignment = HorizontalAlignment.Right,
                Spacing = 8
            };
            buttons.Children.Add(cancelButton);
            buttons.Children.Add(okButton);
            body.Children.Add(buttons);
            dialog.Content = body;

            await dialog.ShowDialog(owner);
            return chosen;
        });
    }

    private static Window CreateModalWindow(string title, double width, double height) => new()
    {
        Title = title,
        Width = width,
        MinHeight = height,
        SizeToContent = SizeToContent.Height,
        CanResize = false,
        WindowStartupLocation = WindowStartupLocation.CenterOwner
    };

    private static Control BuildDialogLayout(string message, IEnumerable<Button> buttons)
    {
        StackPanel root = new() { Spacing = 16, Margin = new Thickness(16) };
        root.Children.Add(new ScrollViewer
        {
            MaxHeight = 320,
            Content = new TextBlock { Text = message, TextWrapping = TextWrapping.Wrap }
        });
        StackPanel row = new()
        {
            Orientation = Orientation.Horizontal,
            HorizontalAlignment = HorizontalAlignment.Right,
            Spacing = 8
        };
        foreach (Button b in buttons)
            row.Children.Add(b);
        root.Children.Add(row);
        return root;
    }
}
