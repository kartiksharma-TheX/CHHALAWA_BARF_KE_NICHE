// Chhalawa.UI — the uGUI face of the settings menu.
//
// This class owns *how the menu looks* and nothing else: which label sits in which row, how a slider
// is laid out, what colour a modified row gets. Every decision the player can feel — which page is
// open, where focus is, what a drag does to the staging copy, when an edit is committed — lives in
// SettingsScreenController, which is covered by edit-mode tests. The split is deliberate: the part
// that is hard to get right is testable without a scene, and this file is only the drawing of it.
//
// Rows are pooled rather than rebuilt. A settings page is opened on nearly every session (look
// sensitivity, subtitles, FOV) and on Android a rebuild per page-flip produces a visible hitch from
// the allocation, so the pool is sized once from the largest page and reused.
using System.Collections.Generic;
using Chhalawa.Core;
using Chhalawa.Core.Settings;
using UnityEngine;
using UnityEngine.UI;

namespace Chhalawa.UI
{
    /// <summary>
    /// Builds and refreshes the settings screen from a <see cref="SettingsScreenController"/>.
    /// Attach to a Canvas child; assign the container, the row template and the button bar.
    /// </summary>
    public sealed class SettingsScreenView : MonoBehaviour
    {
        [Header("Layout")]
        [SerializeField] RectTransform rowContainer;
        [SerializeField] GameObject rowTemplate;
        [SerializeField] Text pageTitle;
        [SerializeField] Text helpLine;
        [SerializeField] Text statusLine;

        [Header("Buttons")]
        [SerializeField] Button previousPageButton;
        [SerializeField] Button nextPageButton;
        [SerializeField] Button applyButton;
        [SerializeField] Button revertButton;
        [SerializeField] Button defaultsButton;
        [SerializeField] Button closeButton;

        [Header("Colours")]
        [SerializeField] Color normalColor = new Color(0.82f, 0.84f, 0.88f, 1f);
        [SerializeField] Color focusedColor = new Color(1f, 1f, 1f, 1f);
        [SerializeField] Color disabledColor = new Color(0.45f, 0.47f, 0.5f, 1f);
        [SerializeField] Color modifiedColor = new Color(1f, 0.85f, 0.45f, 1f);

        readonly List<RowWidgets> _pool = new List<RowWidgets>();
        SettingsScreenController _controller;
        bool _ready;

        /// <summary>One pooled row: the widgets, kept so a refresh is a write, never an allocation.</summary>
        sealed class RowWidgets
        {
            public GameObject Root;
            public Button Button;
            public Text Label;
            public Text Value;
            public Image Fill;
            public RectTransform Track;
        }

        /// <summary>
        /// Binds the view to a live controller. Call after <see cref="SettingsScreenController.Open"/>
        /// or let this call it; the view never creates the controller so the boot path stays in one place.
        /// </summary>
        public void Bind(SettingsScreenController controller, bool openMenu)
        {
            if (_controller != null)
            {
                _controller.Changed -= Refresh;
                _controller.FocusMoved -= OnFocusMoved;
                _controller.SettingsChanged -= OnSettingsChanged;
            }

            _controller = controller;
            if (_controller == null)
            {
                gameObject.SetActive(false);
                return;
            }

            _controller.Changed += Refresh;
            _controller.FocusMoved += OnFocusMoved;
            _controller.SettingsChanged += OnSettingsChanged;

            WireButtons();
            gameObject.SetActive(true);

            if (openMenu) _controller.Open();
            EnsurePool();
            Refresh();
        }

        void OnDestroy()
        {
            if (_controller == null) return;
            _controller.Changed -= Refresh;
            _controller.FocusMoved -= OnFocusMoved;
            _controller.SettingsChanged -= OnSettingsChanged;
        }

        // ── Wiring ────────────────────────────────────────────────────────────────────

        void WireButtons()
        {
            // `-=` before `+=` so a second Bind (a scene reload, a re-open) cannot double-fire.
            if (previousPageButton != null)
            {
                previousPageButton.onClick.RemoveListener(OnPreviousPage);
                previousPageButton.onClick.AddListener(OnPreviousPage);
            }
            if (nextPageButton != null)
            {
                nextPageButton.onClick.RemoveListener(OnNextPage);
                nextPageButton.onClick.AddListener(OnNextPage);
            }
            if (applyButton != null)
            {
                applyButton.onClick.RemoveListener(OnApply);
                applyButton.onClick.AddListener(OnApply);
            }
            if (revertButton != null)
            {
                revertButton.onClick.RemoveListener(OnRevert);
                revertButton.onClick.AddListener(OnRevert);
            }
            if (defaultsButton != null)
            {
                defaultsButton.onClick.RemoveListener(OnDefaults);
                defaultsButton.onClick.AddListener(OnDefaults);
            }
            if (closeButton != null)
            {
                closeButton.onClick.RemoveListener(OnClose);
                closeButton.onClick.AddListener(OnClose);
            }
        }

        void OnPreviousPage() => _controller.MovePage(-1);
        void OnNextPage() => _controller.MovePage(1);
        void OnApply() => _controller.Apply();
        void OnRevert() => _controller.Revert();
        void OnDefaults() => _controller.ResetPageToDefaults();

        void OnClose()
        {
            _controller.Close();
            gameObject.SetActive(false);
        }

        void OnSettingsChanged() => Refresh();

        // ── Row pool ──────────────────────────────────────────────────────────────────

        /// <summary>
        /// Sizes the pool to the largest page. Done once: the number of rows per page is fixed by
        /// <see cref="SettingsMenuModel"/>, so a page flip never allocates.
        /// </summary>
        void EnsurePool()
        {
            if (_ready || rowTemplate == null || rowContainer == null) return;

            var largest = 0;
            var pages = _controller.Pages;
            for (var i = 0; i < pages.Count; i++)
                largest = Mathf.Max(largest, SettingsMenuModel.ForPage(pages[i]).Count);

            for (var i = _pool.Count; i < largest; i++)
            {
                var instance = Instantiate(rowTemplate, rowContainer);
                instance.SetActive(false);
                var widgets = new RowWidgets
                {
                    Root = instance,
                    Button = instance.GetComponent<Button>(),
                    Label = FindText(instance, "Label"),
                    Value = FindText(instance, "Value"),
                    Fill = FindImage(instance, "Fill"),
                    Track = FindRect(instance, "Track")
                };

                var index = i;
                if (widgets.Button != null)
                {
                    widgets.Button.onClick.AddListener(() => OnRowClicked(index));
                }
                _pool.Add(widgets);
            }

            if (_pool.Count > 0) rowTemplate.SetActive(false);
            _ready = true;
        }

        static Text FindText(GameObject root, string name)
        {
            var transforms = root.GetComponentsInChildren<Transform>(true);
            for (var i = 0; i < transforms.Length; i++)
            {
                if (transforms[i].name != name) continue;
                return transforms[i].GetComponent<Text>();
            }
            return null;
        }

        static Image FindImage(GameObject root, string name)
        {
            var transforms = root.GetComponentsInChildren<Transform>(true);
            for (var i = 0; i < transforms.Length; i++)
            {
                if (transforms[i].name != name) continue;
                return transforms[i].GetComponent<Image>();
            }
            return null;
        }

        static RectTransform FindRect(GameObject root, string name)
        {
            var transforms = root.GetComponentsInChildren<Transform>(true);
            for (var i = 0; i < transforms.Length; i++)
            {
                if (transforms[i].name != name) continue;
                return transforms[i].GetComponent<RectTransform>();
            }
            return null;
        }

        // ── Refresh ───────────────────────────────────────────────────────────────────

        /// <summary>
        /// Repaints from the controller. Cheap by construction: the row count is fixed, so this is a
        /// pass of property writes over an existing pool.
        /// </summary>
        void Refresh()
        {
            if (_controller == null) return;
            if (!_ready) EnsurePool();

            var views = _controller.BuildViews();

            if (pageTitle != null)
                pageTitle.text = $"{_controller.CurrentPage}  ({_controller.PageIndex + 1}/{_controller.PageCount})";

            for (var i = 0; i < _pool.Count; i++)
            {
                var widgets = _pool[i];
                if (i >= views.Count)
                {
                    if (widgets.Root.activeSelf) widgets.Root.SetActive(false);
                    continue;
                }

                if (!widgets.Root.activeSelf) widgets.Root.SetActive(true);
                Paint(widgets, views[i], i == _controller.RowIndex);
            }

            if (helpLine != null)
            {
                var focused = _controller.FocusedRow;
                var row = focused == null ? null : FindView(views, focused);
                helpLine.text = row == null || row.Value.HelpText == null ? string.Empty : row.Value.HelpText;
            }

            if (statusLine != null)
                statusLine.text = _controller.HasUnsavedChanges ? "Unsaved changes" : string.Empty;

            if (applyButton != null) applyButton.interactable = true;
            if (revertButton != null) revertButton.interactable = _controller.HasUnsavedChanges;
        }

        struct ViewSlot
        {
            public SettingsRowView Value;
        }

        static ViewSlot? FindView(List<SettingsRowView> views, SettingRow row)
        {
            for (var i = 0; i < views.Count; i++)
            {
                if (views[i].Row == row) return new ViewSlot { Value = views[i] };
            }
            return null;
        }

        /// <summary>Writes one row's widgets. Focus wins over modified, which wins over enabled.</summary>
        void Paint(RowWidgets widgets, SettingsRowView view, bool focused)
        {
            if (widgets.Label != null)
            {
                widgets.Label.text = view.Label;
                widgets.Label.color = !view.Enabled ? disabledColor
                    : focused ? focusedColor
                    : view.Modified ? modifiedColor
                    : normalColor;
            }

            if (widgets.Value != null)
            {
                var option = view.OptionText;
                widgets.Value.text = string.IsNullOrEmpty(option) ? view.ValueText : option;
                widgets.Value.color = !view.Enabled ? disabledColor
                    : focused ? focusedColor
                    : normalColor;
            }

            if (widgets.Fill != null)
            {
                // A slider is drawn as a filled track; every other control shows no fill at all.
                var showsFill = view.Row != null && view.Row.Kind == SettingControlKind.Slider;
                widgets.Fill.enabled = showsFill;
                if (showsFill)
                {
                    var fill = widgets.Fill.rectTransform;
                    fill.anchorMin = new Vector2(0f, 0f);
                    fill.anchorMax = new Vector2(Mathf.Clamp01(view.NormalizedValue), 1f);
                    fill.offsetMin = Vector2.zero;
                    fill.offsetMax = Vector2.zero;
                }
            }

            if (widgets.Track != null && view.Row != null)
                widgets.Track.gameObject.SetActive(view.Row.Kind == SettingControlKind.Slider);

            if (widgets.Button != null) widgets.Button.interactable = view.Enabled;
        }

        void OnFocusMoved(SettingsPage page, int rowIndex) => Refresh();

        void OnRowClicked(int poolIndex)
        {
            if (_controller == null) return;

            // Clicking a row moves focus to it and activates it: the same two steps a gamepad A press
            // makes, so touch and gamepad cannot drift apart.
            var delta = poolIndex - _controller.RowIndex;
            if (delta != 0) _controller.MoveRow(delta);
            _controller.ActivateFocused();
        }

        // ── Drag support ──────────────────────────────────────────────────────────────

        /// <summary>
        /// Commit a slider drag. The view supplies the new normalised value; the controller decides
        /// what it means and marks the staging copy dirty.
        /// </summary>
        public void OnSliderDragged(float normalizedValue) =>
            _controller?.SetFocusedValue(Mathf.Clamp01(normalizedValue));
    }
}
