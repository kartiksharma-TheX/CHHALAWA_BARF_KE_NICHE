// Chhalawa.World — encounter request passed from a trigger to the AI layer without a direct dependency.
namespace Chhalawa.World.Streaming
{
    /// <summary>What a StalkerEncounter trigger asks the AI layer to do.</summary>
    public sealed class EncounterHook
    {
        public string TriggerId;
        public string ProfileId;
        public string EncounterKind;
        public ZoneTrigger Trigger;
    }
}
