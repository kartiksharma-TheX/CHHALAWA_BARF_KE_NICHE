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

        static void Fail(string message)
        {
            Debug.LogError($"[Build] {message}");
            if (Application.isBatchMode)
                EditorApplication.Exit(1);
        }
    }
}
#endif
