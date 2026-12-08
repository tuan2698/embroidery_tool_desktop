using System.Globalization;
using MauTheu.Application;

namespace MauTheu.Desktop.Composition;

public static class DesktopPesDiagnosticFormatter
{
    public static string FormatReason(string reason, Func<string, string> text) => reason switch
    {
        "no_fill_rows" => text("PesDiagReasonNoFillRows"),
        "no_grid_motion" => text("PesDiagReasonNoGridMotion"),
        "unsafe_geometry" => text("PesDiagReasonUnsafeGeometry"),
        _ => string.IsNullOrWhiteSpace(reason) ? text("PesDiagReasonNoFillRows") : reason
    };

    public static string FormatItem(ExportDiagnostic diagnostic, Func<string, string> text, CultureInfo culture)
    {
        string reason = FormatReason(diagnostic.Reason, text);
        string color = string.IsNullOrWhiteSpace(diagnostic.Color) ? "?" : diagnostic.Color;
        string stitch = string.IsNullOrWhiteSpace(diagnostic.Stitch) ? "?" : diagnostic.Stitch;
        if (diagnostic.IsFallback)
        {
            string effective = string.IsNullOrWhiteSpace(diagnostic.EffectiveStitch) ? "RUN" : diagnostic.EffectiveStitch;
            return string.Format(culture, text("PesDiagFallbackItem"),
                diagnostic.Region, color, stitch, effective, reason);
        }
        return string.Format(culture, text("PesDiagOmittedItem"),
            diagnostic.Region, color, stitch, reason);
    }

    public static string FormatConfirmationBody(PesPartialExportPrompt prompt, Func<string, string> text, CultureInfo culture)
    {
        string lines = string.Join(Environment.NewLine,
            prompt.OmittedRegions.Select(item => "• " + FormatItem(item, text, culture)));
        string body = string.Format(culture, text("PesConfirmPartialBody"),
            prompt.OmittedRegions.Count, Environment.NewLine, lines);
        if (prompt.FallbackNotices.Count > 0)
        {
            string fallbackItems = string.Join("; ",
                prompt.FallbackNotices.Select(item => FormatItem(item, text, culture)));
            string advisory = string.Format(culture, text("PesExportFallbackAdvisory"),
                prompt.FallbackNotices.Count, fallbackItems);
            body = $"{body}{Environment.NewLine}{Environment.NewLine}{advisory}";
        }
        return body;
    }

    public static string FormatCompletedNotice(DrawUpdate update, bool partialConfirmed,
        Func<string, string> text, CultureInfo culture)
    {
        List<string> parts = [];
        IReadOnlyList<ExportDiagnostic> omitted = update.OmittedDiagnostics;
        if (partialConfirmed && omitted.Count > 0)
        {
            string items = string.Join("; ", omitted.Select(item => FormatItem(item, text, culture)));
            parts.Add(string.Format(culture, text("PesExportPartialSavedNotice"), omitted.Count, items));
        }
        IReadOnlyList<ExportDiagnostic> fallbacks = update.FallbackDiagnostics;
        if (fallbacks.Count > 0)
        {
            string items = string.Join("; ", fallbacks.Select(item => FormatItem(item, text, culture)));
            parts.Add(string.Format(culture, text("PesExportFallbackAdvisory"), fallbacks.Count, items));
        }
        return string.Join(" ", parts);
    }

    public static string FormatFailureDetails(DrawUpdate update, Func<string, string> text, CultureInfo culture)
    {
        if (update.ExportDiagnostics.Count > 0)
            return string.Join("; ", update.ExportDiagnostics.Select(item => FormatItem(item, text, culture)));
        if (update.Region > 0 && !string.IsNullOrWhiteSpace(update.Color))
            return string.Format(culture, text("PesDiagSingleRegion"), update.Region, update.Color);
        return "";
    }
}
