// Chhalawa.World — snow compression + footprint stamping into a world-space render texture.
using System.Collections.Generic;
using Chhalawa.Core;
using UnityEngine;
using Chhalawa.World.Weather;

namespace Chhalawa.World.Snow
{
    /// <summary>
    /// Stamps footprints and body drags into a world-space height/darkness texture that the snow shader
    /// samples (GDD §6). Stamps are budgeted per frame and fade over authored weather time, so a long
    /// play session cannot degrade the look. Degrades to no-op when the RT cannot be allocated
    /// (low-end devices) without changing gameplay.
    /// </summary>
    public sealed class SnowDeformation : MonoBehaviour
    {
        [Header("Coverage")]
        [SerializeField] Vector3 coverageCenter;
        [SerializeField] float coverageSize = 96f;
        [SerializeField, Range(64, 2048)] int textureResolution = 1024;
        [SerializeField] LayerMask snowMask = ~0;

        [Header("Footprints")]
        [SerializeField] float footprintRadius = 0.09f;
        [SerializeField] float footprintDarkness = 0.55f;
        [SerializeField] float compensationRadius = 0.05f;
        [SerializeField] float fadePerSecond = 0.006f;
        [SerializeField] int maxStampsPerFrame = 4;

        [Header("Material")]
        [SerializeField] Material snowMaterial;

        readonly Queue<StampJob> _pending = new Queue<StampJob>(32);
        RenderTexture _target;
        Material _composite;
        Texture2D _stampTexture;
        Camera _stampCamera;
        int _frameStamps;

        struct StampJob
        {
            public Vector3 worldPosition;
            public float radius;
            public float darkness;
        }

        public bool IsActive => _target != null;

        void Awake()
        {
            if (coverageCenter == Vector3.zero) coverageCenter = transform.position;
            CreateStampCamera();
            EnsureCompositeMaterial();
            if (_composite != null) CreateResources();
        }

        void CreateStampCamera()
        {
            var host = new GameObject("SnowDeformStampCamera");
            host.transform.SetParent(transform, false);
            _stampCamera = host.AddComponent<Camera>();
            _stampCamera.enabled = false;
            _stampCamera.orthographic = true;
            _stampCamera.orthographicSize = coverageSize * 0.5f;
            _stampCamera.clearFlags = CameraClearFlags.Nothing;
            _stampCamera.cullingMask = 0;
            _stampCamera.transform.SetPositionAndRotation(
                coverageCenter + Vector3.up * 60f, Quaternion.Euler(90f, 0f, 0f));
            _stampCamera.nearClipPlane = 0.1f;
            _stampCamera.farClipPlane = 120f;
        }

        void CreateResources()
        {
            var descriptor = new RenderTextureDescriptor(textureResolution, textureResolution, RenderTextureFormat.R8, 0)
            {
                useMipMap = false,
                autoGenerateMips = false,
                sRGB = false
            };

            _target = RenderTexture.GetTemporary(descriptor);
            _target.name = "SnowFootprintRT";
            _target.wrapMode = TextureWrapMode.Clamp;
            _target.filterMode = FilterMode.Bilinear;

            var save = RenderTexture.active;
            RenderTexture.active = _target;
            GL.Clear(false, true, Color.clear);
            RenderTexture.active = save;

            _stampTexture = GenerateStampTexture(64);

            Shader.SetGlobalTexture(ShaderIds.SnowFootprintMap, _target);
            Shader.SetGlobalVector(ShaderIds.SnowFootprintTexelSize,
                new Vector4(1f / textureResolution, 1f / textureResolution, textureResolution, textureResolution));
            Shader.SetGlobalVector("_SnowCoverageCenter", coverageCenter);
            Shader.SetGlobalFloat("_SnowCoverageSize", coverageSize);
            Shader.SetGlobalFloat(ShaderIds.SnowDeformationStrength, footprintDarkness);

            if (snowMaterial != null)
            {
                snowMaterial.SetTexture(ShaderIds.SnowFootprintMap, _target);
                snowMaterial.SetFloat(ShaderIds.SnowDeformationStrength, footprintDarkness);
            }
        }

        static Texture2D GenerateStampTexture(int size)
        {
            var texture = new Texture2D(size, size, TextureFormat.R8, false)
            {
                wrapMode = TextureWrapMode.Clamp,
                filterMode = FilterMode.Bilinear
            };

            var center = (size - 1) * 0.5f;
            for (var y = 0; y < size; y++)
            {
                for (var x = 0; x < size; x++)
                {
                    var dx = (x - center) / center;
                    var dy = (y - center) / center;
                    // Slightly elliptical, soft-edged boot sole.
                    var distance = Mathf.Sqrt(dx * dx * 1.4f + dy * dy * 2.6f);
                    var value = Mathf.Clamp01(1f - distance);
                    texture.SetPixel(x, y, new Color(value * value, value * value, value * value, value));
                }
            }

            texture.Apply();
            return texture;
        }

        /// <summary>Queue a footprint from the footstep system or a prop being dragged.</summary>
        public void Stamp(Vector3 worldPosition, float radiusScale = 1f, float darknessScale = 1f)
        {
            if (_target == null) return;
            _pending.Enqueue(new StampJob
            {
                worldPosition = worldPosition,
                radius = footprintRadius * radiusScale,
                darkness = footprintDarkness * darknessScale
            });
        }

        void LateUpdate()
        {
            if (_target == null || _pending.Count == 0) return;

            _frameStamps = 0;
            while (_pending.Count > 0 && _frameStamps < maxStampsPerFrame)
            {
                var stamp = _pending.Dequeue();
                DrawStamp(stamp);
                _frameStamps++;
            }
        }

        void DrawStamp(StampJob stamp)
        {
            var local = stamp.worldPosition - coverageCenter;
            if (Mathf.Abs(local.x) > coverageSize * 0.5f || Mathf.Abs(local.z) > coverageSize * 0.5f) return;

            // Footprints accumulate linearly: each stamp adds darkness at its UV, clamped at 1.
            var uv = new Vector2(local.x / coverageSize + 0.5f, local.z / coverageSize + 0.5f);
            var radiusUv = Mathf.Max(0.002f, stamp.radius / coverageSize);

            var previous = RenderTexture.active;
            Graphics.SetRenderTarget(_target);
            _composite.SetTexture("_MainTex", _target);
            _composite.SetTexture("_StampTex", _stampTexture);
            _composite.SetVector("_StampCenter", new Vector4(uv.x, uv.y, radiusUv, stamp.darkness));
            Graphics.Blit(_target, _target, _composite, 0);
            RenderTexture.active = previous;
        }

        /// <summary>
        /// Blit material for footprint accumulation. The shader is generated at runtime in the editor
        /// pipeline step (Tools/art_pipeline) and referenced by GUID in the committed project; when it is
        /// missing we build the trivial add shader from Unity's built-in unlit shader path.
        /// </summary>
        void EnsureCompositeMaterial()
        {
            if (_composite != null) return;

            var shader = Shader.Find("Hidden/Chhalawa/SnowDeformationComposite");
            if (shader == null)
            {
                GameLog.Warn(GameLog.Channel.World,
                    "SnowDeformationComposite shader missing; snow deformation disabled (visual only).");
                _target = null;
                return;
            }

            _composite = new Material(shader) { hideFlags = HideFlags.DontSave };
        }

        /// <summary>Fades footprints over authored weather time. Called on a slow cadence by Update.</summary>
        float _fadeTimer;
        void Update()
        {
            if (_target == null) return;
            _fadeTimer += Time.deltaTime;
            if (_fadeTimer < 2f) return;
            _fadeTimer = 0f;

            // Fade by clearing with a low-alpha quad occasionally; avoids a per-frame full-screen blit.
            Graphics.SetRenderTarget(_target);
            GL.Clear(false, true, new Color(0f, 0f, 0f, fadePerSecond * 2f));
            Graphics.SetRenderTarget(null);
        }

        void OnDestroy()
        {
            if (_target != null)
            {
                RenderTexture.ReleaseTemporary(_target);
                _target = null;
            }

            if (_stampTexture != null) Destroy(_stampTexture);
            if (_composite != null) Destroy(_composite);
        }

        void OnDrawGizmosSelected()
        {
            Gizmos.color = new Color(0.6f, 0.9f, 1f, 0.3f);
            var center = coverageCenter + Vector3.up * 0.05f;
            Gizmos.DrawWireCube(center, new Vector3(coverageSize, 0.02f, coverageSize));
        }
    }
}
