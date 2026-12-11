// Chhalawa.UI — settings screen controller: paging, navigation, staged edits and apply.
//
// Deliberately view-agnostic: this class owns *what* the menu does (which page, which row is
// focused, what a click changes, when an edit becomes permanent) and a thin uGUI view owns *how* it
// looks. That keeps the hardest part of a settings screen — staged edits that can be reverted, and
// accessibility-critical navigation that must work with gamepad, keyboard and touch alike — testable
// without a scene.
using System;
using System.Collections.Generic;
using Chhalawa.Core;
using Chhalawa.Core.Localization;
using Chhalawa.Core.Settings;

namespace Chhalawa.UI
{
    /// <summary>Read-only snapshot the view renders. One entry per visible row.</summary>
    public readonly struct SettingsRowView
    {
        public SettingsRowView(SettingRow row, string label, string valueText, string optionText,
            bool enabled, bool modified, float normalizedValue, string helpText)
        {
            Row = row;
            Label = label;
            ValueText = valueText;
            OptionText = optionText;
            Enabled = enabled;
            Modified = modified;
            NormalizedValue = normalizedValue;
            HelpText = helpText;
        }

        public readonly SettingRow Row;
        public readonly string Label;
        /// <summary>Formatted value for sliders and toggles ("0.85", "On").</summary>
        public readonly string ValueText;
        /// <summary>Localised option name for enums ("Hinglish"); empty for other kinds.</summary>
        public readonly string OptionText;
        public readonly bool Enabled;
        /// <summary>True when this row differs from the value the menu opened with.</summary>
        public readonly bool Modified;
        public readonly float NormalizedValue;
        public readonly string HelpText;
    }

    /// <summary>
    /// Settings screen state machine. Edits are applied to a staging copy; <see cref="Apply"/> commits
    /// them through <see cref="SettingsService"/> (which clamps and persists), <see cref="Revert"/>
    /// throws them away. The menu opens with focus on the first row of the first page, never on a
    /// text field, so it is usable with a gamepad and a screen reader from the first frame.
    /// </summary>
    public sealed class SettingsScreenController : IDisposable
    {
        readonly SettingsService _settings;
        readonly LocaleService _locale;
        readonly List<SettingsPage> _pages = new List<SettingsPage>(5);

        GameSettingsData _staging;
        int _pageIndex;
        int _rowIndex;
        bool _dirty;

        public SettingsScreenController(SettingsService settings, LocaleService locale = null)
        {
            _settings = settings ?? throw new ArgumentNullException(nameof(settings));
            _locale = locale;

            for (var page = SettingsPage.Graphics; page <= SettingsPage.System; page++)
                _pages.Add(page);

            _staging = _settings.Current.Clone();
            CurrentPage = _pages[0];
        }

        public SettingsPage CurrentPage { get; private set; }
        public int PageCount => _pages.Count;
        public int PageIndex => _pageIndex;
        public int RowIndex => _rowIndex;
        public bool HasUnsavedChanges => _dirty || StagingDiffersFromLive();
        public bool IsOpen { get; private set; }

        /// <summary>The staged copy the view and the rows write into.</summary>
        public GameSettingsData Staging => _staging;

        /// <summary>
        /// True when the staged copy differs from what the service currently holds.
        /// <para>
        /// A view can write straight into <see cref="Staging"/> (a drag on a slider that the
        /// controller never routed through <see cref="SetFocusedValue"/>), so "has the user edited
        /// something?" cannot be a flag that only the controller's own setters raise. Comparing the
        /// two snapshots answers the question from the data, which is where the answer lives.
        /// </para>
        /// </summary>
        bool StagingDiffersFromLive()
        {
            if (_staging == null || _settings == null || _settings.Current == null) return false;
            // The JSON form is the persisted schema, so this compares exactly what a save would store.
            return _staging.ToJson().ToJson(false) != _settings.Current.ToJson().ToJson(false);
        }

        /// <summary>Raised whenever the visible rows change; the view rebuilds from <see cref="Rows"/>.</summary>
        public event Action Changed;
        /// <summary>Raised when a page or row is focused, so the view can scroll it into view.</summary>
        public event Action<SettingsPage, int> FocusMoved;

        public IReadOnlyList<SettingsPage> Pages => _pages;

        public IReadOnlyList<SettingRow> Rows => SettingsMenuModel.ForPage(CurrentPage);

        /// <summary>Clamps the row cursor after a page change or when a row becomes disabled.</summary>
        public int RowCount => Rows.Count;

        public SettingRow FocusedRow
        {
            get
            {
                var rows = Rows;
                if (rows.Count == 0) return null;
                if (_rowIndex < 0) _rowIndex = 0;
                if (_rowIndex >= rows.Count) _rowIndex = rows.Count - 1;
                return rows[_rowIndex];
            }
        }

        public void Open()
        {
            // Re-stage from the live settings every time the menu opens so an outside change (a locale
            // switch, a platform default) is never overwritten by a stale staging copy.
            _staging = _settings.Current.Clone();
            _dirty = false;
            IsOpen = true;
            _pageIndex = 0;
            CurrentPage = _pages[0];
            _rowIndex = FirstEnabledRow();
            Changed?.Invoke();
            FocusMoved?.Invoke(CurrentPage, _rowIndex);
        }

        public void Close()
        {
            IsOpen = false;
            // Closing without applying discards staged edits; the game keeps running on live settings.
            _staging = _settings.Current.Clone();
            _dirty = false;
            Changed?.Invoke();
        }

        // ── Navigation ────────────────────────────────────────────────────────────────

        public void NextPage()
        {
            MovePage(1);
        }

        public void PreviousPage()
        {
            MovePage(-1);
        }

        public void MovePage(int direction)
        {
            if (direction == 0 || _pages.Count == 0) return;
            _pageIndex = ((_pageIndex + direction) % _pages.Count + _pages.Count) % _pages.Count;
            CurrentPage = _pages[_pageIndex];
            _rowIndex = FirstEnabledRow();
            Changed?.Invoke();
            FocusMoved?.Invoke(CurrentPage, _rowIndex);
        }

        public void SetPage(SettingsPage page)
        {
            var index = _pages.IndexOf(page);
            if (index < 0 || index == _pageIndex) return;
            _pageIndex = index;
            CurrentPage = page;
            _rowIndex = FirstEnabledRow();
            Changed?.Invoke();
            FocusMoved?.Invoke(CurrentPage, _rowIndex);
        }

        /// <summary>Moves the focus by `delta` rows, skipping rows that are disabled.</summary>
        public void MoveRow(int delta)
        {
            var rows = Rows;
            if (rows.Count == 0 || delta == 0) return;

            var index = _rowIndex;
            var remaining = Math.Abs(delta);
            var step = Math.Sign(delta);
            for (var guard = 0; guard < remaining; guard++)
            {
                var next = index + step;
                // Wrapping keeps a hold-to-scroll from sticking at the ends of a page.
                if (next < 0) next = rows.Count - 1;
                if (next >= rows.Count) next = 0;
                index = next;

                var candidate = rows[index];
                if (candidate.Kind == SettingControlKind.ReadOnly || !IsRowEnabled(candidate))
                    continue;
                break;
            }

            if (index == _rowIndex) return;
            _rowIndex = index;
            FocusMoved?.Invoke(CurrentPage, _rowIndex);
        }

        // ── Editing ───────────────────────────────────────────────────────────────────

        /// <summary>Steps the focused control by `direction` (d-pad left/right, gamepad bumpers).</summary>
        public void StepFocused(int direction)
        {
            var row = FocusedRow;
            if (row == null || direction == 0 || !IsRowEnabled(row)) return;

            switch (row.Kind)
            {
                case SettingControlKind.Enum:
                    SettingsMenuModel.CycleEnum(row, _staging, direction);
                    break;
                case SettingControlKind.Slider:
                {
                    var step = SliderStep(row);
                    row.SetValue(_staging, row.GetValue(_staging) + step * Math.Sign(direction));
                    break;
                }
                case SettingControlKind.Toggle:
                    row.SetValue(_staging, row.GetValue(_staging) >= 0.5f ? 0f : 1f);
                    break;
                default:
                    return;
            }

            MarkDirty();
        }

        /// <summary>Activates the focused row (gamepad A / advance, tap).</summary>
        public void ActivateFocused()
        {
            var row = FocusedRow;
            if (row == null || !IsRowEnabled(row)) return;
            if (row.Kind == SettingControlKind.Action) return; // actions are wired by the view

            StepFocused(1);
        }

        /// <summary>Direct write for a slider the view is dragging.</summary>
        public void SetFocusedValue(float value)
        {
            var row = FocusedRow;
            if (row == null || !IsRowEnabled(row)) return;
            if (row.Kind != SettingControlKind.Slider) return;
            row.SetValue(_staging, value);
            MarkDirty();
        }

        /// <summary>Resets every row on the current page to the shipped default.</summary>
        public void ResetPageToDefaults()
        {
            var defaults = new GameSettingsData();
            var rows = Rows;
            for (var i = 0; i < rows.Count; i++)
            {
                var row = rows[i];
                row.SetValue(_staging, row.GetValue(defaults));
            }
            MarkDirty();
        }

        public void Apply()
        {
            if (!_dirty && !StagingDiffersFromLive())
            {
                SettingsChanged?.Invoke();
                return;
            }

            // Commit through the service so clamping, change notification and persistence all run.
            // The mutation reads the staged copy, so the menu never has to duplicate service logic.
            var snapshot = _staging.Clone();
            _settings.Update(working => working.CopyFrom(snapshot), $"menu:{CurrentPage}");
            _staging = _settings.Current.Clone();
            _dirty = false;

            if (_locale != null) _locale.SetLanguage(_settings.Current.subtitleLanguage);
            SettingsChanged?.Invoke();
            Changed?.Invoke();
        }

        public void Revert()
        {
            _staging = _settings.Current.Clone();
            _dirty = false;
            Changed?.Invoke();
        }

        /// <summary>Raised after settings are committed, so the graphics/applier can respond.</summary>
        public event Action SettingsChanged;

        // ── View data ─────────────────────────────────────────────────────────────────

        public List<SettingsRowView> BuildViews()
        {
            var rows = Rows;
            var defaults = new GameSettingsData();
            var views = new List<SettingsRowView>(rows.Count);

            for (var i = 0; i < rows.Count; i++)
            {
                var row = rows[i];
                var value = row.GetValue(_staging);
                var enabled = IsRowEnabled(row);

                string optionText = string.Empty;
                if (row.Kind == SettingControlKind.Enum && row.EnumKeys != null)
                {
                    var index = (int)Math.Round(value - row.Min);
                    if (index >= 0 && index < row.EnumKeys.Length)
                        optionText = Resolve(row.EnumKeys[index]);
                }

                views.Add(new SettingsRowView(
                    row,
                    Resolve(row.LabelKey),
                    FormatValue(row, value),
                    optionText,
                    enabled,
                    Math.Abs(value - row.GetValue(defaults)) > 0.0001f,
                    row.Max > row.Min ? (value - row.Min) / (row.Max - row.Min) : 0f,
                    string.IsNullOrEmpty(row.HelpKey) ? string.Empty : Resolve(row.HelpKey)));
            }

            return views;
        }

        /// <summary>Short announcement for a screen reader or the gamepad focus tooltip.</summary>
        public string DescribeFocusedRow()
        {
            var views = BuildViews();
            if (views.Count == 0) return string.Empty;
            var view = views[Math.Clamp(_rowIndex, 0, views.Count - 1)];
            var value = string.IsNullOrEmpty(view.OptionText) ? view.ValueText : view.OptionText;
            return string.IsNullOrEmpty(value) ? view.Label : $"{view.Label}: {value}";
        }

        // ── Helpers ───────────────────────────────────────────────────────────────────

        int FirstEnabledRow()
        {
            var rows = Rows;
            for (var i = 0; i < rows.Count; i++)
                if (rows[i].Kind != SettingControlKind.ReadOnly && IsRowEnabled(rows[i]))
                    return i;
            return 0;
        }

        /// <summary>A row is enabled unless its own predicate says otherwise (absent predicate = enabled).</summary>
        static bool IsRowEnabled(SettingRow row) => row.IsEnabled == null || row.IsEnabled.Invoke();

        /// <summary>A slider with 101 steps feels like a percentage; longer ranges get a coarser step.</summary>
        static float SliderStep(SettingRow row)
        {
            var span = row.Max - row.Min;
            if (row.WholeNumbers) return 1f;
            if (span <= 1.5f) return 0.01f;
            if (span <= 5f) return 0.05f;
            return Math.Max(1f, (float)Math.Round(span / 40f));
        }

        static string FormatValue(SettingRow row, float value) => row.Kind switch
        {
            SettingControlKind.Toggle => value >= 0.5f ? "On" : "Off",
            SettingControlKind.Slider => FormatSlider(row, value),
            _ => string.Empty
        };

        /// <summary>Sliders read as whole numbers or to two decimals, formatted invariantly.</summary>
        static string FormatSlider(SettingRow row, float value)
        {
            var culture = System.Globalization.CultureInfo.InvariantCulture;
            if (row.WholeNumbers) return ((int)Math.Round(value)).ToString(culture);
            return value.ToString("0.##", culture);
        }

        string Resolve(string key)
        {
            if (_locale == null || string.IsNullOrEmpty(key)) return key ?? string.Empty;
            return _locale.Get(key);
        }

        void MarkDirty()
        {
            _dirty = true;
            Changed?.Invoke();
        }

        public void Dispose()
        {
            Changed = null;
            FocusMoved = null;
            SettingsChanged = null;
        }
    }
}
