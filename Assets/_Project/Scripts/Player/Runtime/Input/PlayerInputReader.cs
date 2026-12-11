// Chhalawa.Player — Input System bindings created in code (no committed .inputactions GUID risk),
// with keyboard/mouse, gamepad and touch merged into one frame.
using System;
using Chhalawa.Core;
using Chhalawa.Core.Settings;
using UnityEngine;
using UnityEngine.InputSystem;

namespace Chhalawa.Player.Input
{
    public enum InputActionId
    {
        Move = 0,
        Look = 1,
        Sprint = 2,
        Crouch = 3,
        Prone = 4,
        Interact = 5,
        Lean = 6,
        DoorPeek = 7,
        Flashlight = 8,
        Radio = 9,
        Polaroid = 10,
        Pause = 11
    }

    /// <summary>
    /// Owns the InputAction assets for gameplay. Actions are built in <see cref="Build"/> so the same
    /// layout exists on every platform without shipping a binary .inputactions dependency.
    /// </summary>
    public sealed class PlayerInputReader : MonoBehaviour, IInputSource
    {
        [Header("Look")]
        [SerializeField] float mouseSensitivityScale = 0.08f;
        [SerializeField] float stickSensitivityScale = 2.2f;
        [SerializeField] float touchLookScale = 0.9f;

        [Header("Behaviour")]
        [SerializeField] bool enableOnAwake = true;
        [SerializeField] bool enableTouchFallback = true;

        InputActionMap _gameplay;
        InputAction _move, _look, _sprint, _crouch, _prone, _interact, _lean, _doorPeek, _flashlight, _radio, _polaroid, _pause;

        Vector2 _lookAccumulator;
        bool _built;
        bool _previousInteract;
        float _previousLean;
        InputDeviceKind _device = InputDeviceKind.KeyboardMouse;

        SettingsService _settings;
        readonly TouchInputState _touch = new TouchInputState();

        public TouchInputState Touch => _touch;
        public bool IsAvailable => _built && _gameplay != null;
        public InputDeviceKind PreferredDevice => _device;
        public bool UsingGamepad { get; private set; }

        /// <summary>True while a touch overlay owns the input layer (handheld devices).</summary>
        public bool TouchFallbackEnabled => enableTouchFallback;

        /// <summary>Toggled by the UI when the player switches to touch controls in settings.</summary>
        public void SetTouchFallbackEnabled(bool enabled)
        {
            if (enableTouchFallback == enabled) return;
            enableTouchFallback = enabled;
            if (!enabled) _touch.Reset();
        }

        /// <summary>Set by the pause/menu layer so gameplay input is released while UI owns the pointer.</summary>
        public bool InputSuppressed { get; set; }

        void Awake()
        {
            Build();
            if (enableOnAwake) Enable();
        }

        public void Bind(SettingsService settings)
        {
            _settings = settings;
            if (settings == null) return;
            settings.Changed += OnSettingsChanged;
        }

        void OnSettingsChanged(object sender, SettingsChangedEventArgs args)
        {
            if (args?.Settings == null) return;
            enableTouchFallback = args.Settings.touchControlsEnabled;
        }

        void OnDestroy()
        {
            if (_settings != null) _settings.Changed -= OnSettingsChanged;
            Dispose();
        }

        /// <summary>Builds all actions once. Safe to call repeatedly.</summary>
        public void Build()
        {
            if (_built) return;

            _gameplay = new InputActionMap("Gameplay");

            _move = _gameplay.AddAction("Move", InputActionType.Value, expectedControlLayout: "Vector2");
            _move.AddCompositeBinding("2DVector")
                .With("Up", "<Keyboard>/w")
                .With("Down", "<Keyboard>/s")
                .With("Left", "<Keyboard>/a")
                .With("Right", "<Keyboard>/d");
            _move.AddBinding("<Gamepad>/leftStick");

            _look = _gameplay.AddAction("Look", InputActionType.Value, expectedControlLayout: "Vector2");
            _look.AddBinding("<Mouse>/delta");
            _look.AddBinding("<Gamepad>/rightStick").WithProcessor("stickDeadzone(min=0.15,max=0.95)");

            _sprint = _gameplay.AddAction("Sprint", InputActionType.Button);
            _sprint.AddBinding("<Keyboard>/leftShift");
            _sprint.AddBinding("<Gamepad>/leftStickPress");

            _crouch = _gameplay.AddAction("Crouch", InputActionType.Button);
            _crouch.AddBinding("<Keyboard>/leftCtrl");
            _crouch.AddBinding("<Keyboard>/c");
            _crouch.AddBinding("<Gamepad>/buttonEast");

            _prone = _gameplay.AddAction("Prone", InputActionType.Button);
            _prone.AddBinding("<Keyboard>/z");
            _prone.AddBinding("<Gamepad>/dpad/down");

            _interact = _gameplay.AddAction("Interact", InputActionType.Button);
            _interact.AddBinding("<Keyboard>/e");
            _interact.AddBinding("<Mouse>/leftButton");
            _interact.AddBinding("<Gamepad>/buttonSouth");

            _lean = _gameplay.AddAction("Lean", InputActionType.Value, expectedControlLayout: "Axis");
            _lean.AddCompositeBinding("1DAxis")
                .With("Negative", "<Keyboard>/q")
                .With("Positive", "<Keyboard>/e");
            _lean.AddBinding("<Gamepad>/leftTrigger").WithProcessor("axisDeadzone(min=0.2,max=0.9)").WithProcessor("invert");
            _lean.AddBinding("<Gamepad>/rightTrigger").WithProcessor("axisDeadzone(min=0.2,max=0.9)");

            _doorPeek = _gameplay.AddAction("DoorPeek", InputActionType.Button);
            _doorPeek.AddBinding("<Keyboard>/space");
            _doorPeek.AddBinding("<Gamepad>/rightStickPress");

            _flashlight = _gameplay.AddAction("Flashlight", InputActionType.Button);
            _flashlight.AddBinding("<Keyboard>/f");
            _flashlight.AddBinding("<Gamepad>/dpad/up");

            _radio = _gameplay.AddAction("Radio", InputActionType.Button);
            _radio.AddBinding("<Keyboard>/r");
            _radio.AddBinding("<Gamepad>/dpad/left");

            _polaroid = _gameplay.AddAction("Polaroid", InputActionType.Button);
            _polaroid.AddBinding("<Keyboard>/p");
            _polaroid.AddBinding("<Gamepad>/dpad/right");

            _pause = _gameplay.AddAction("Pause", InputActionType.Button);
            _pause.AddBinding("<Keyboard>/escape");
            _pause.AddBinding("<Gamepad>/start");

            _built = true;
        }

        public void Enable()
        {
            if (!_built) Build();
            _gameplay.Enable();
            InputSystem.onActionChange -= OnActionChange;
            InputSystem.onActionChange += OnActionChange;
        }

        public void Disable()
        {
            InputSystem.onActionChange -= OnActionChange;
            _gameplay?.Disable();
            _touch.Reset();
        }

        void OnActionChange(object actionOrMap, InputActionChange change)
        {
            if (change != InputActionChange.ActionPerformed && change != InputActionChange.BoundControlsChanged) return;
            if (actionOrMap is not InputAction action) return;

            var control = action.activeControl;
            if (control == null) return;

            _device = control.device switch
            {
                Gamepad => InputDeviceKind.Gamepad,
                Touchscreen => InputDeviceKind.Touch,
                _ => InputDeviceKind.KeyboardMouse
            };
            UsingGamepad = _device == InputDeviceKind.Gamepad;
        }

        public PlayerInputFrame Poll(float deltaTime)
        {
            if (!_built || _gameplay == null) return PlayerInputFrame.None;
            if (InputSuppressed) return PlayerInputFrame.None;

            var settings = _settings?.Current;
            var sensitivity = Mathf.Max(0.01f, settings?.lookSensitivity ?? 1f);
            var stickSensitivity = Mathf.Max(0.01f, settings?.gamepadLookSensitivity ?? 1f);
            var invert = settings?.invertY ?? false;

            var move = _move.ReadValue<Vector2>();
            var rawLook = _look.ReadValue<Vector2>();

            var scale = UsingGamepad ? stickSensitivityScale * stickSensitivity * deltaTime : mouseSensitivityScale * sensitivity;
            var look = rawLook * scale;
            if (UsingGamepad) look *= 60f * Mathf.Max(0.0001f, deltaTime);
            if (invert) look.y = -look.y;

            var interactHeld = _interact.IsPressed();
            var interactPressed = interactHeld && !_previousInteract;
            _previousInteract = interactHeld;

            var lean = _lean.ReadValue<float>();
            if (Mathf.Abs(lean - _previousLean) < 0.02f && Mathf.Abs(lean) < 0.05f) lean = 0f;
            _previousLean = lean;

            // Touch layer takes priority when a finger is on the stick.
            if (enableTouchFallback && _touch.Active)
            {
                if (_touch.MoveAxis.sqrMagnitude > move.sqrMagnitude) move = _touch.MoveAxis;
                look += _touch.LookDelta * touchLookScale;
                lean = Mathf.Abs(_touch.LeanAxis) > 0.05f ? _touch.LeanAxis : lean;
            }

            var frame = new PlayerInputFrame(
                move,
                look,
                _sprint.IsPressed() || (enableTouchFallback && _touch.SprintHeld),
                _sprint.WasPressedThisFrame(),
                _crouch.IsPressed() || (enableTouchFallback && _touch.CrouchHeld),
                _prone.WasPressedThisFrame(),
                interactHeld || (enableTouchFallback && _touch.InteractHeld),
                interactPressed || (enableTouchFallback && _touch.InteractPressed),
                lean,
                _doorPeek.IsPressed() || (enableTouchFallback && _touch.DoorPeekHeld),
                _flashlight.WasPressedThisFrame() || (enableTouchFallback && _touch.FlashlightPressed),
                _radio.WasPressedThisFrame() || (enableTouchFallback && _touch.RadioPressed),
                _polaroid.WasPressedThisFrame() || (enableTouchFallback && _touch.PolaroidPressed),
                _pause.WasPressedThisFrame() || (enableTouchFallback && _touch.PausePressed),
                enableTouchFallback ? _touch.DoorPeekYaw : look.x * 0.5f,
                enableTouchFallback ? _touch.DoorPeekPitch : look.y * 0.5f,
                _device,
                true);

            if (enableTouchFallback) _touch.ClearTransient();
            return frame;
        }

        /// <summary>Keyboard/mouse rebinding entry point used by the settings menu.</summary>
        public bool TryRebind(InputActionId id, string controlPath, out string error)
        {
            error = null;
            if (!_built)
            {
                error = "Input actions are not built yet.";
                return false;
            }

            var action = ActionFor(id);
            if (action == null)
            {
                error = $"No action mapped for {id}.";
                return false;
            }

            try
            {
                action.ApplyBindingOverride(0, new InputBinding { overridePath = controlPath, overrideInteractions = controlPath == null ? null : string.Empty });
                PlayerPrefs.SetString($"cbl.bind.{id}", controlPath ?? string.Empty);
                PlayerPrefs.Save();
                return true;
            }
            catch (Exception exception)
            {
                error = exception.Message;
                GameLog.Warn(GameLog.Channel.Player, $"Rebind failed for {id}: {exception.Message}");
                return false;
            }
        }

        public void RestoreSavedBindings()
        {
            if (!_built) return;
            foreach (InputActionId id in Enum.GetValues(typeof(InputActionId)))
            {
                var path = PlayerPrefs.GetString($"cbl.bind.{id}", string.Empty);
                if (string.IsNullOrEmpty(path)) continue;
                ActionFor(id)?.ApplyBindingOverride(0, new InputBinding { overridePath = path });
            }
        }

        public void ResetBindings()
        {
            if (!_built) return;
            foreach (InputActionId id in Enum.GetValues(typeof(InputActionId)))
            {
                ActionFor(id)?.RemoveAllBindingOverrides();
                PlayerPrefs.DeleteKey($"cbl.bind.{id}");
            }
            PlayerPrefs.Save();
        }

        InputAction ActionFor(InputActionId id) => id switch
        {
            InputActionId.Move => _move,
            InputActionId.Look => _look,
            InputActionId.Sprint => _sprint,
            InputActionId.Crouch => _crouch,
            InputActionId.Prone => _prone,
            InputActionId.Interact => _interact,
            InputActionId.Lean => _lean,
            InputActionId.DoorPeek => _doorPeek,
            InputActionId.Flashlight => _flashlight,
            InputActionId.Radio => _radio,
            InputActionId.Polaroid => _polaroid,
            InputActionId.Pause => _pause,
            _ => null
        };

        public void Dispose()
        {
            _gameplay?.Dispose();
            _gameplay = null;
            _built = false;
        }
    }
}
