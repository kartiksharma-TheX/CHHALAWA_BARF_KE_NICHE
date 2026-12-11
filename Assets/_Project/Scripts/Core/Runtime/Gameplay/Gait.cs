// Chhalawa.Core — locomotion vocabulary shared by the controller, audio, animation and AI assemblies.

namespace Chhalawa.Core.Gameplay
{
    /// <summary>
    /// Locomotion stance. Lives in Core because footsteps, AI hearing, animation blending and the
    /// player controller all speak in these terms; putting it in Chhalawa.Player would force every
    /// consumer to reference the player assembly.
    /// </summary>
    public enum Gait
    {
        Idle = 0,
        Walk = 1,
        Sprint = 2,
        Crouch = 3,
        Prone = 4
    }

    public static class GaitExtensions
    {
        /// <summary>Noise radius in metres, used by AI hearing and authored scare gating.</summary>
        public static float NoiseRadius(this Gait gait) => gait switch
        {
            Gait.Sprint => 14f,
            Gait.Walk => 8f,
            Gait.Crouch => 2.5f,
            Gait.Prone => 1f,
            _ => 0f
        };

        public static float SpeedMultiplier(this Gait gait) => gait switch
        {
            Gait.Sprint => 2.32f,
            Gait.Crouch => 0.55f,
            Gait.Prone => 0.29f,
            _ => 1f
        };

        public static bool IsCrouched(this Gait gait) => gait is Gait.Crouch or Gait.Prone;
    }
}
