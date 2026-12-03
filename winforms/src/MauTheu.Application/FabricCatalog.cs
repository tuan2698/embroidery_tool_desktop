using MauTheu.Domain;

namespace MauTheu.Application;

public static class FabricCatalog
{
    public static IReadOnlyList<FabricPreset> TrialPresets { get; } = Array.AsReadOnly<FabricPreset>(
    [
        new("Cotton", 0.40m),
        new("Pique", 0.45m),
        new("Jersey", 0.45m),
        new("Denim", 0.45m),
        new("Fleece", 0.50m),
        new("Terry", 0.50m)
    ]);
}
