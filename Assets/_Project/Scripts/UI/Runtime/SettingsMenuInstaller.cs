// Chhalawa.UI — installs the settings screen into a running game.
//
// The controller is created and owned here, so there is exactly one settings state machine per
// session. The view is a separate component that this installer binds; it holds no state of its own
// beyond its widget pool, which is why a scene reload cannot leave a stale staging copy behind.
//
// The menu is built in code rather than authored as a prefab: it has no art dependency (a vertical
// list of labels and buttons), and building it means the layout cannot drift from the row model in
// SettingsMenuModel the way a hand-authored prefab silently would.
using Chhalawa.Core;
using Chhalawa.Core.Bootstrap;
using Chhalawa.Core.Localization;
using Chhalawa.Core.Settings;
using UnityEngine;
using UnityEngine.UI;

namespace Chhalawa.UI
{
    /// <summary>
    /// Creates the settings controller and a canvas for it, and exposes <see cref="Toggle"/> so the
    /// pause menu, the boot flow and the title screen all open the same instance.
    /// </summary>
    [DefaultExecutionOrder(-500)]
    public sealed class SettingsMenuInstaller : MonoBehaviour, IServiceInstaller
    {
        [Header("Behaviour")]
        [SerializeField] bool openOnStart;
        [SerializeField] KeyCode toggleKey = KeyCode.Escape;
        [SerializeField] bool showOnPause = true;

        [Header("Look")]
        [SerializeField] Color backdropColor = new Color(0.04f, 0.05f, 0.07f, 0.96f);
        [SerializeField] Color textColor = new Color(0.88f, 0.9f, 0.94f, 1f);
        [SerializeField] Color accentColor = new Color(0.85f, 0.45f, 0.2f, 1f);
        [SerializeField] int referenceHeight = 1080;

        public int Order => -500;

        /// <summary>The live controller. Null until <see cref="Install"/> has run.</summary>
        public SettingsScreenController Controller { get; private set; }

        /// <summary>The view this installer built, so a pause menu can force a repaint.</summary>
        public SettingsScreenView View { get; private set; }

        Canvas _canvas;
        bool _visible;

        public void Install(GameServices services)
        {
            services.TryGet(out SettingsService settings);
            services.TryGet(out LocaleService locale);

            if (settings == null)
            {
                GameLog.Warn(GameLog.Channel.UI,
                    "Settings menu not installed: no SettingsService in the container.");
                return;
            }

            Controller = new SettingsScreenController(settings, locale);

            _canvas = BuildCanvas();
            View = _canvas.gameObject.AddComponent<SettingsScreenView>();
            View.Bind(Controller, openMenu: false);

            _visible = false;
            _canvas.gameObject.SetActive(false);

            if (openOnStart) Toggle();

            GameLog.Info(GameLog.Channel.UI,
                $"Settings menu ready: {Controller.PageCount} pages, {Controller.RowCount} rows on page 1.");
        }

        void OnDestroy()
        {
            if (Controller == null) return;
            Controller.Dispose();
            Controller = null;
        }

        void Update()
        {
            if (Controller == null) return;
            if (!Input.GetKeyDown(toggleKey)) return;
            Toggle();
        }

        /// <summary>Opens the menu if it is closed, closes it (discarding staged edits) if it is open.</summary>
        public void Toggle()
        {
            if (Controller == null) return;

            if (_visible)
            {
                Controller.Close();
                _canvas.gameObject.SetActive(false);
                _visible = false;
                Time.timeScale = 1f;
                return;
            }

            _canvas.gameObject.SetActive(true);
            Controller.Open();
            _visible = true;
            if (showOnPause) Time.timeScale = 0f;
        }

        public bool IsVisible => _visible;

        /// <summary>
        /// Builds the canvas, the scrollable row container and the button bar. Kept deliberately plain:
        /// one full-screen backdrop, a vertical list, and a status line.
        /// </summary>
        Canvas BuildCanvas()
        {
            var root = new GameObject("SettingsCanvas", typeof(Canvas), typeof(CanvasScaler),
                                      typeof(GraphicRaycaster));
            root.transform.SetParent(transform, false);

            var canvas = root.GetComponent<Canvas>();
            canvas.renderMode = RenderMode.ScreenSpaceOverlay;

            var scaler = root.GetComponent<CanvasScaler>();
            scaler.uiScaleMode = CanvasScaler.ScaleMode.ScaleWithScreenSize;
            scaler.referenceResolution = new Vector2(1920f, referenceHeight);
            scaler.screenMatchMode = CanvasScaler.ScreenMatchMode.MatchWidthOrHeight;
            scaler.matchWidthOrHeight = 0.5f;

            AddImage(root.transform, "Backdrop", backdropColor, Vector2.zero, Vector2.one);

            var list = AddRect(root.transform, "RowContainer", new Vector2(0.05f, 0.15f),
                               new Vector2(0.95f, 0.9f));
            var layout = list.gameObject.AddComponent<VerticalLayoutGroup>();
            layout.spacing = 8f;
            layout.childForceExpandHeight = false;
            layout.childControlHeight = true;
            layout.padding = new RectOffset(24, 24, 16, 16);

            var title = AddText(root.transform, "PageTitle", textColor, 40,
                                new Vector2(0.05f, 0.91f), new Vector2(0.95f, 0.98f));
            var help = AddText(root.transform, "HelpLine", textColor, 26,
                               new Vector2(0.05f, 0.09f), new Vector2(0.95f, 0.14f));
            var status = AddText(root.transform, "StatusLine", accentColor, 26,
                                 new Vector2(0.05f, 0.04f), new Vector2(0.95f, 0.09f));

            var bar = AddRect(root.transform, "ButtonBar", new Vector2(0.05f, 0.005f),
                              new Vector2(0.95f, 0.045f));
            var barLayout = bar.gameObject.AddComponent<HorizontalLayoutGroup>();
            barLayout.spacing = 12f;
            barLayout.childForceExpandWidth = true;
            barLayout.childControlWidth = true;

            AddButton(bar, "Previous", "<< Back");
            AddButton(bar, "Revert", "Revert");
            AddButton(bar, "Defaults", "Defaults");
            AddButton(bar, "Apply", "Apply");
            AddButton(bar, "Next", "Next >>");

            // The view finds its widgets by name, so the names here are the contract with it.
            var view = root.AddComponent<SettingsScreenView>();
            AssignViewFields(view, list, title, help, status, bar);

            return canvas;
        }

        /// <summary>
        /// Hands the built widgets to the view. Serialized fields cannot be set from code, so this
        /// method exists instead of a prefab: it is the one place that knows how the two classes meet.
        /// </summary>
        void AssignViewFields(SettingsScreenView view, RectTransform list, Text title, Text help,
                              Text status, RectTransform bar)
        {
            var template = BuildRowTemplate(list);
            var binding = view.GetType();
            const System.Reflection.BindingFlags flags =
                System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic |
                System.Reflection.BindingFlags.Public;

            void Set(string name, object value)
            {
                var field = binding.GetField(name, flags);
                if (field != null) field.SetValue(view, value);
            }

            Set("rowContainer", list);
            Set("rowTemplate", template);
            Set("pageTitle", title);
            Set("helpLine", help);
            Set("statusLine", status);

            var buttons = bar.GetComponentsInChildren<Button>(true);
            for (var i = 0; i < buttons.Length; i++)
            {
                var name = buttons[i].name;
                if (name == "Previous") Set("previousPageButton", buttons[i]);
                else if (name == "Next") Set("nextPageButton", buttons[i]);
                else if (name == "Apply") Set("applyButton", buttons[i]);
                else if (name == "Revert") Set("revertButton", buttons[i]);
                else if (name == "Defaults") Set("defaultsButton", buttons[i]);
            }
        }

        /// <summary>
        /// Builds the inactive row template the view pools from: a label on the left, a value on the
        /// right, and a fill bar for sliders.
        /// </summary>
        GameObject BuildRowTemplate(RectTransform parent)
        {
            var row = AddRect(parent, "RowTemplate", Vector2.zero, Vector2.one);
            var layout = row.gameObject.AddComponent<LayoutElement>();
            layout.minHeight = 56f;
            layout.preferredHeight = 56f;

            var background = row.gameObject.AddComponent<Image>();
            background.color = new Color(1f, 1f, 1f, 0.04f);

            var button = row.gameObject.AddComponent<Button>();
            button.targetGraphic = background;

            AddText(row.transform, "Label", textColor, 28,
                    new Vector2(0.01f, 0f), new Vector2(0.7f, 1f));
            AddText(row.transform, "Value", textColor, 28,
                    new Vector2(0.7f, 0f), new Vector2(0.99f, 1f));

            var track = AddRect(row.transform, "Track", new Vector2(0.01f, 0.08f),
                                new Vector2(0.99f, 0.18f));
            var fill = AddImage(track, "Fill", accentColor, Vector2.zero, Vector2.one);
            fill.raycastTarget = false;

            row.gameObject.SetActive(false);
            return row.gameObject;
        }

        static RectTransform AddRect(Transform parent, string name, Vector2 anchorMin, Vector2 anchorMax)
        {
            var gameObject = new GameObject(name, typeof(RectTransform));
            gameObject.transform.SetParent(parent, false);
            var rect = gameObject.GetComponent<RectTransform>();
            rect.anchorMin = anchorMin;
            rect.anchorMax = anchorMax;
            rect.offsetMin = Vector2.zero;
            rect.offsetMax = Vector2.zero;
            return rect;
        }

        static Image AddImage(Transform parent, string name, Color color,
                              Vector2 anchorMin, Vector2 anchorMax)
        {
            var rect = AddRect(parent, name, anchorMin, anchorMax);
            var image = rect.gameObject.AddComponent<Image>();
            image.color = color;
            return image;
        }

        static Text AddText(Transform parent, string name, Color color, int size,
                            Vector2 anchorMin, Vector2 anchorMax)
        {
            var rect = AddRect(parent, name, anchorMin, anchorMax);
            var text = rect.gameObject.AddComponent<Text>();
            text.color = color;
            text.fontSize = size;
            text.alignment = TextAnchor.MiddleLeft;
            text.raycastTarget = false;
            // Unity's built-in font ships in every player build; a project font asset is optional.
            text.font = Resources.GetBuiltinResource<Font>("LegacyRuntime.ttf");
            return text;
        }

        static Button AddButton(Transform parent, string name, string caption)
        {
            var rect = AddRect(parent, name, Vector2.zero, Vector2.one);
            var image = rect.gameObject.AddComponent<Image>();
            image.color = new Color(1f, 1f, 1f, 0.1f);
            var button = rect.gameObject.AddComponent<Button>();
            button.targetGraphic = image;

            var label = AddText(rect.transform, "Caption", Color.white, 24, Vector2.zero, Vector2.one);
            label.alignment = TextAnchor.MiddleCenter;
            label.text = caption;
            return button;
        }
    }
}
