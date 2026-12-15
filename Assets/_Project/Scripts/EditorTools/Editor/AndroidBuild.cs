// Chhalawa.EditorTools — one-command Android APK build for the vertical slice.
//
// Everything an installable Android 10+ (API 29) APK needs is set here explicitly, so the
// build does not depend on which platform the editor happens to be switched to:
//
//   menu:    Chhalawa/Build/Android APK
//   batch:   Unity -batchmode -quit -projectPath . \
//              -executeMethod Chhalawa.EditorTools.AndroidBuild.PerformBuild
//
// Output: Builds/chhalawa-barf-ke-niche.apk (debug-keystore signed — installable directly;
// swap in a release keystore via Player Settings for store submission).
#if UNITY_EDITOR
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.Build;
using UnityEditor.Build.Reporting;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;

namespace Chhalawa.EditorTools
{
    public static class AndroidBuild
    {
        public const string OutputPath = "Builds/chhalawa-barf-ke-niche.apk";
        const string AndroidUrpPath = "Assets/_Project/Settings/URP/URP_Chhalawa_Android.asset";

        [MenuItem("Chhalawa/Build/Android APK")]
        public static void PerformBuild()
        {
            // Android 10+ (API 29) floor, both ARM architectures, IL2CPP (ARM64 requires it).
            PlayerSettings.Android.minSdkVersion = AndroidSdkVersions.AndroidApiLevel29;
            PlayerSettings.Android.targetArchitectures =
                AndroidArchitecture.ARMv7 | AndroidArchitecture.ARM64;
            PlayerSettings.SetScriptingBackend(NamedBuildTarget.Android,
                ScriptingImplementation.IL2CPP);
            PlayerSettings.SetManagedStrippingLevel(NamedBuildTarget.Android,
                ManagedStrippingLevel.Disabled); // GameSettingsData.CopyFrom reflects over fields
            PlayerSettings.defaultInterfaceOrientation = UIOrientation.LandscapeLeft;

            // The slice look ships per-platform: Android gets its own URP asset
            // (0.85x render scale, 2x MSAA — the 33.3 ms budget).
            var androidUrp = AssetDatabase.LoadAssetAtPath<RenderPipelineAsset>(AndroidUrpPath);
            if (androidUrp == null)
            {
                Fail($"missing {AndroidUrpPath} — run Tools/unity_assets/generate_assets.py");
                return;
            }
            GraphicsSettings.defaultRenderPipeline = androidUrp;

            // Switching the active target mid-method triggers a domain reload that
            // silently aborts the build in batchmode. The workflow passes
            // `-buildTarget android` so the switch already happened at startup;
            // the guard keeps local menu use safe too.
            if (EditorUserBuildSettings.activeBuildTarget != BuildTarget.Android)
            {
                if (!EditorUserBuildSettings.SwitchActiveBuildTarget(
                        BuildTargetGroup.Android, BuildTarget.Android))
                {
                    Fail("could not switch the active build target to Android "
                         + "(is the Android Build Support module installed?)");
                    return;
                }
                Fail("active build target was not Android - re-run with -buildTarget android "
                     + "so the switch happens before the build method starts");
                return;
            }

            EditorUserBuildSettings.buildAppBundle = false; // classic .apk, not .aab

            var scenes = EditorBuildSettings.scenes
                .Where(scene => scene.enabled && File.Exists(scene.path))
                .Select(scene => scene.path)
                .ToArray();
            if (scenes.Length == 0)
            {
                Fail("no enabled scenes in EditorBuildSettings — "
 + "ProjectSettings/EditorBuildSettings.asset should list the four zone scenes");
                return;
            }

            var options = new BuildPlayerOptions
            {
                scenes = scenes,
                locationPathName = OutputPath,
                target = BuildTarget.Android,
                options = BuildOptions.None,
            };

            RepairNullRendererFeatureLists();

            var report = BuildPipeline.BuildPlayer(options);
            var summary = report.summary;
            if (summary.result == BuildResult.Succeeded)
            {
                var sizeMb = summary.totalSize / (1024.0 * 1024.0);
                Debug.Log($"[Build] APK ready: {OutputPath} ({sizeMb:F1} MB, "
 + $"{summary.totalErrors} errors) — Android "
 + $"{PlayerSettings.Android.minSdkVersion}+, "
 + $"{PlayerSettings.Android.targetArchitectures}");
                if (Application.isBatchMode)
                    EditorApplication.Exit(0);
            }
            else
            {
                Fail($"build {summary.result}: {summary.totalErrors} error(s), "
 + $"{summary.totalWarnings} warning(s) — see the Editor log");
            }
        }

        // URP 17.3's ScreenSpaceAmbientOcclusionPersistentResourcesStripper runs
        // during BuildPlayer (via GraphicsSettings OnBeforeSerialize) and does
        // `foreach (rendererFeature in rendererData.rendererFeatures)` at
        // ScreenSpaceAmbientOcclusionStripper.cs:52. A null list throws there and
        // the exception wedges the batch process instead of failing the build.
        // Walk every pipeline asset the stripper can see: log its view
        // (RENDERERDIAG lines surface through the workflow's failure handler)
        // and repair a null feature list by writing an explicit empty list.
        static void RepairNullRendererFeatureLists()
        {
            string[] guids = AssetDatabase.FindAssets("t:UniversalRenderPipelineAsset");
            Debug.Log("[Build] RENDERERDIAG pipeline-count=" + guids.Length
                + " default=" + GraphicsSettings.defaultRenderPipeline);
            foreach (string guid in guids)
            {
                string path = AssetDatabase.GUIDToAssetPath(guid);
                var rp = AssetDatabase.LoadAssetAtPath<UniversalRenderPipelineAsset>(path);
                if (rp == null) continue;
                var rpSo = new SerializedObject(rp);
                SerializedProperty listProp = rpSo.FindProperty("m_RendererDataList");
                int size = (listProp != null && listProp.isArray) ? listProp.arraySize : -1;
                Debug.Log("[Build] RENDERERDIAG pipeline=" + path + " list-size=" + size);
                if (listProp == null || !listProp.isArray) continue;
                for (int i = 0; i < listProp.arraySize; i++)
                {
                    var entry = listProp.GetArrayElementAtIndex(i).objectReferenceValue;
                    if (entry == null)
                    {
                        // Self-heal: rebind by our naming convention (X.asset ->
                        // X_Renderer.asset). Also reports whether the renderer
                        // asset itself even imports (load=False means it does not).
                        string expected = path.Substring(0, path.Length - ".asset".Length)
                            + "_Renderer.asset";
                        var rebound = AssetDatabase.LoadAssetAtPath<ScriptableRendererData>(expected);
                        Debug.Log("[Build] RENDERERDIAG " + path + "[" + i
                            + "]=MISSING-REFERENCE rebind=" + expected
                            + " load=" + (rebound != null));
                        if (rebound == null) continue;
                        listProp.GetArrayElementAtIndex(i).objectReferenceValue = rebound;
                        rpSo.ApplyModifiedPropertiesWithoutUndo();
                        entry = rebound;
                    }
                    var data = entry as ScriptableRendererData;
                    bool nullList = data == null || data.rendererFeatures == null;
                    int count = (data != null && data.rendererFeatures != null)
                        ? data.rendererFeatures.Count : -1;
                    Debug.Log("[Build] RENDERERDIAG " + path + "[" + i + "]=" + entry.name
                        + " type=" + entry.GetType().Name
                        + " features-null=" + nullList + " count=" + count);
                    if (data == null || data.rendererFeatures != null) continue;
                    var dataSo = new SerializedObject(entry);
                    SerializedProperty feats = dataSo.FindProperty("m_RendererFeatures");
                    if (feats == null || !feats.isArray)
                    {
                        Debug.Log("[Build] RENDERERDIAG repair-failed: no m_RendererFeatures on "
                            + entry.name);
                        continue;
                    }
                    // Force a write so the asset ends up with an explicit empty list.
                    feats.arraySize = 1;
                    dataSo.ApplyModifiedPropertiesWithoutUndo();
                    dataSo.Update();
                    feats = dataSo.FindProperty("m_RendererFeatures");
                    feats.DeleteArrayElementAtIndex(0);
                    dataSo.ApplyModifiedPropertiesWithoutUndo();
                    AssetDatabase.SaveAssets();
                    Debug.Log("[Build] RENDERERDIAG repaired " + entry.name
                        + " features-null-now=" + (data.rendererFeatures == null));
                }
            }
        }

        static void Fail(string message)
        {
            Debug.LogError($"[Build] {message}");
            if (Application.isBatchMode)
                EditorApplication.Exit(1);
        }
    }
}
#endif
