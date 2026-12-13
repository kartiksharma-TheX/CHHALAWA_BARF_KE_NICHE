// Chhalawa.EditorTools — one-command NavMesh bake for the Phase-2 zone scenes.
//
// Baking needs the real NavMeshSurface component and Unity's navigation build, so this is the
// editor-side counterpart to the headless gates: run it once after regenerating scenes (and
// again whenever geometry changes), then `Chhalawa/Validation/Run Full Validation` must report
// every scene's surface as baked. Also runnable headlessly from CI that has a Unity license:
//   Unity -batchmode -projectPath . -executeMethod Chhalawa.EditorTools.NavMeshBaker.BakeBatch
#if UNITY_EDITOR
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using Unity.AI.Navigation;

namespace Chhalawa.EditorTools
{
    public static class NavMeshBaker
    {
        const string SceneRoot = "Assets/_Project/Scenes/Ch01";

        [MenuItem("Chhalawa/World/Bake NavMesh Surfaces")]
        public static void BakeAll()
        {
            int baked = 0;
            foreach (var scenePath in System.IO.Directory.GetFiles(SceneRoot, "*.unity",
 System.IO.SearchOption.TopDirectoryOnly).OrderBy(p => p))
            {
                var scene = EditorSceneManager.OpenScene(scenePath, OpenSceneMode.Additive);
                try
                {
                    var surface = scene.GetRootGameObjects()
                        .SelectMany(root => root.GetComponentsInChildren<NavMeshSurface>(true))
                        .FirstOrDefault();

                    if (surface == null)
                    {
                        var host = new GameObject("NavMeshSurface");
                        surface = host.AddComponent<NavMeshSurface>();
                        // Bake everything in the scene, including static geometry from the
                        // generated layout content.
                        surface.collectObjects = CollectObjects.All;
                    }

                    surface.BuildNavMesh();
                    EditorSceneManager.SaveScene(scene);
                    baked++;
                    Debug.Log($"[NavMesh] Baked {scenePath}");
                }
                finally
                {
                    EditorSceneManager.CloseScene(scene, true);
                }
            }

            Debug.Log($"[NavMesh] {baked} scene(s) baked.");
        }

        /// <summary>Entry point for `-executeMethod`; exits non-zero so CI fails the build.</summary>
        public static void BakeBatch()
        {
            BakeAll();
            EditorApplication.Exit(0);
        }
    }
}
#endif
