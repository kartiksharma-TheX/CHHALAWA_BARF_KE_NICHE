// Chhalawa.Audio — authored mixer buses. Names must match Assets/_Project/Settings/Audio/ChhalawaMixer.mixer.
namespace Chhalawa.Audio
{
    public enum AudioBus
    {
        Master = 0,
        Music = 1,
        Ambience = 2,
        Sfx = 3,
        Voice = 4,
        Radio = 5,
        UI = 6
    }

    /// <summary>Surface identity drives footstep sets and reverb choice (GDD §11).</summary>
    public enum SurfaceKind
    {
        Snow = 0,
        PackedSnow = 1,
        Ice = 2,
        Wood = 3,
        Slate = 4,
        Stone = 5,
        Soil = 6,
        Rug = 7,
        Gravel = 8,
        Metal = 9
    }

    /// <summary>Reverb zones referenced by trigger volumes in interiors and the forest corridor.</summary>
    public enum ReverbZone
    {
        None = 0,
        OpenAirForest = 1,
        DhabaTinShed = 2,
        MansionCorridor = 3,
        MansionRoom = 4,
        ObriCellar = 5,
        BusInterior = 6,
        SnowCave = 7
    }

    public static class AudioBusNames
    {
        public const string Master = "Master";
        public const string Music = "Music";
        public const string Ambience = "Ambience";
        public const string Sfx = "Sfx";
        public const string Voice = "Voice";
        public const string Radio = "Radio";
        public const string UI = "UI";

        public static string For(AudioBus bus) => bus switch
        {
            AudioBus.Music => Music,
            AudioBus.Ambience => Ambience,
            AudioBus.Sfx => Sfx,
            AudioBus.Voice => Voice,
            AudioBus.Radio => Radio,
            AudioBus.UI => UI,
            _ => Master
        };

        public static readonly string[] All = { Master, Music, Ambience, Sfx, Voice, Radio, UI };
    }
}
