using MauTheu.Domain;

namespace MauTheu.Application;

public static class FabricCatalog
{
    public static IReadOnlyList<FabricPreset> TrialPresets { get; } = Array.AsReadOnly<FabricPreset>(
    [
        new("Cotton", 0.35m, 0.36m, 0.25m, 0.45m, 2.00m, 90, "auto"),
        new("Pique",  0.36m, 0.38m, 0.35m, 0.55m, 1.80m, 90, "edge_zigzag"),
        new("Jersey", 0.38m, 0.38m, 0.40m, 0.60m, 1.80m, 45, "edge_zigzag"),
        new("Denim",  0.36m, 0.38m, 0.20m, 0.45m, 2.20m, 90, "auto"),
        new("Fleece", 0.38m, 0.38m, 0.40m, 0.60m, 1.60m, 90, "double_zigzag"),
        new("Terry",  0.38m, 0.38m, 0.45m, 0.65m, 1.50m, 90, "double_zigzag")
    ]);
}
