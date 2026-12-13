// Chhalawa.Audio — a collider's surface identity for footsteps and snow deformation.
using UnityEngine;

namespace Chhalawa.Audio
{
    /// <summary>Marks a collider's surface identity for footsteps, snow deformation and reverb choice.</summary>
    public sealed class SurfaceTag : MonoBehaviour
    {
        [SerializeField] SurfaceKind surface = SurfaceKind.Snow;
        public SurfaceKind Surface => surface;

        public void SetSurface(SurfaceKind kind) => surface = kind;
    }}
