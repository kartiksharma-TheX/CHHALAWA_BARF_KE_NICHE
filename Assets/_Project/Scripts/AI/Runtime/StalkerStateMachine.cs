// Chhalawa.AI — the Chhalawa Stalker: a deliberate, authored entity (GDD §10).
using System;
using System.Collections.Generic;
using Chhalawa.Core;
using UnityEngine;

namespace Chhalawa.AI
{
    public enum StalkerState
    {
        Dormant = 0,
        Patrol = 1,
        Investigate = 2,
        Stalk = 3,
        Lure = 4,
        Encounter = 5,
        Retreat = 6,
        Despawn = 7
    }

    /// <summary>Authored navigation zone link (forest trail ↔ road, dhaba rear, mansion veranda).</summary>
    [Serializable]
    public sealed class NavigationLink
    {
        public string linkId = "link_forest_road";
        public Transform entry;
        public Transform exit;
        public float traversalSeconds = 2.4f;
        public bool bidirectional = true;
        public bool requiresCrouch;
    }

    /// <summary>
    /// Deterministic state machine. All transitions are event-driven and logged, so QA can replay a
    /// run from the telemetry stream. The entity never teleports: every appearance is either a
    /// nav-link traversal or an authored spawn from the Encounter Director.
    /// </summary>
    public sealed class StalkerStateMachine : MonoBehaviour
    {
        [Header("Identity")]
        [SerializeField] string entityId = "entity.chhalawa.ch01";
        [SerializeField] StalkerProfile profile;

        [Header("Sensors")]
        [SerializeField] Transform eye;
        [SerializeField] float sightRange = 26f;
        [SerializeField] float sightAngle = 120f;
        [SerializeField] LayerMask occlusionMask = ~0;
        [SerializeField] float hearingRadius = 14f;

        [Header("Movement")]
        [SerializeField] float patrolSpeed = 1.15f;
        [SerializeField] float stalkSpeed = 1.65f;
        [SerializeField] float approachSpeed = 2.4f;
        [SerializeField] float turnSpeedDegrees = 210f;
        [SerializeField] float arriveDistance = 0.9f;

        [Header("Stalking")]
        [SerializeField] float preferredMinDistance = 9f;
        [SerializeField] float preferredMaxDistance = 15f;
        [SerializeField] float reacquireCooldown = 22f;

        readonly List<Transform> _patrolRoute = new List<Transform>(8);
        readonly List<NavigationLink> _links = new List<NavigationLink>(4);

        StalkerState _state = StalkerState.Dormant;
        float _stateTime;
        Vector3 _destination;
        int _patrolIndex;
        float _lastSeenPlayerTime = -999f;
        float _stateCooldown;
        Transform _player;
        bool _playerVisible;
        float _visibilityTimer;
        bool _usingLink;
        float _linkProgress;
        NavigationLink _activeLink;

        public StalkerState State => _state;
        public bool PlayerVisible => _playerVisible;
        public float StateTime => _stateTime;
        public float DistanceToPlayer { get; private set; } = float.PositiveInfinity;
        public StalkerProfile Profile => profile;
        public string EntityId => entityId;

        /// <summary>True while the entity is in the world and can be perceived. Drives audio/visual cues.</summary>
        public bool IsPresent => _state != StalkerState.Dormant && _state != StalkerState.Despawn;

        public event Action<StalkerState, StalkerState> StateChanged;
        public event Action<Vector3> MovementIntent;

        public void Configure(Transform player, StalkerProfile stalkerProfile)
        {
            _player = player;
            if (stalkerProfile != null) profile = stalkerProfile;
            if (eye == null) eye = transform;
        }

        public void SetPatrolRoute(IEnumerable<Transform> waypoints)
        {
            _patrolRoute.Clear();
            if (waypoints == null) return;
            foreach (var waypoint in waypoints)
                if (waypoint != null)
                    _patrolRoute.Add(waypoint);
        }

        public void RegisterLink(NavigationLink link)
        {
            if (link == null || link.entry == null || link.exit == null) return;
            _links.Add(link);
        }

        /// <summary>Activates the entity at an authored anchor (never at the player's position).</summary>
        public void Activate(Vector3 anchor, StalkerState startingState = StalkerState.Patrol)
        {
            transform.position = anchor;
            _stateTime = 0f;
            _stateCooldown = 0f;
            TransitionTo(startingState);
            GameLog.Info(GameLog.Channel.AI, $"Entity '{entityId}' activated at {anchor} → {startingState}");
        }

        public void Deactivate()
        {
            TransitionTo(StalkerState.Despawn);
            gameObject.SetActive(false);
        }

        void Update()
        {
            var delta = Time.deltaTime;
            if (delta <= 0f) return;

            UpdatePerception(delta);
            _stateTime += delta;
            _stateCooldown = Mathf.Max(0f, _stateCooldown - delta);

            if (_usingLink)
            {
                UpdateLinkTraversal(delta);
                return;
            }

            switch (_state)
            {
                case StalkerState.Patrol: TickPatrol(delta); break;
                case StalkerState.Investigate: TickInvestigate(delta); break;
                case StalkerState.Stalk: TickStalk(delta); break;
                case StalkerState.Lure: TickLure(delta); break;
                case StalkerState.Encounter: TickEncounter(delta); break;
                case StalkerState.Retreat: TickRetreat(delta); break;
                case StalkerState.Dormant:
                case StalkerState.Despawn:
                default: break;
            }
        }

        void UpdatePerception(float delta)
        {
            if (_player == null)
            {
                _playerVisible = false;
                DistanceToPlayer = float.PositiveInfinity;
                return;
            }

            var toPlayer = _player.position - eye.position;
            DistanceToPlayer = toPlayer.magnitude;

            var inRange = DistanceToPlayer <= sightRange;
            var inCone = Vector3.Angle(eye.forward, toPlayer) <= sightAngle * 0.5f;
            var occluded = Physics.Raycast(eye.position, toPlayer.normalized, Mathf.Max(0.1f, DistanceToPlayer - 0.35f),
                occlusionMask, QueryTriggerInteraction.Ignore);

            _playerVisible = inRange && inCone && !occluded;
            if (_playerVisible)
            {
                _visibilityTimer += delta;
                _lastSeenPlayerTime = Time.time;
            }
            else
            {
                _visibilityTimer = 0f;
            }
        }

        void TickPatrol(float delta)
        {
            if (_patrolRoute.Count == 0)
            {
                if (_playerVisible && _stateCooldown <= 0f) TransitionTo(StalkerState.Stalk);
                return;
            }

            var target = _patrolRoute[_patrolIndex % _patrolRoute.Count];
            if (MoveToward(target.position, patrolSpeed, delta, arriveDistance))
            {
                _patrolIndex = (_patrolIndex + 1) % _patrolRoute.Count;
                Pause(1.4f);
            }

            // Patrol ignores the player unless they stay visible for a beat — deliberate, not twitchy.
            if (_playerVisible && _visibilityTimer > 1.6f && _stateCooldown <= 0f)
                TransitionTo(StalkerState.Stalk);
        }

        void TickInvestigate(float delta)
        {
            if (MoveToward(_destination, patrolSpeed * 1.15f, delta, arriveDistance))
                Pause(2.2f);

            if (_stateTime > 12f) TransitionTo(StalkerState.Patrol);
            if (_playerVisible && _visibilityTimer > 0.9f) TransitionTo(StalkerState.Stalk);
        }

        void TickStalk(float delta)
        {
            if (_player == null) { TransitionTo(StalkerState.Patrol); return; }

            // Hold the authored distance band: close in when far, drift away when too close.
            var desired = Vector3.Lerp(_player.position, transform.position,
                Mathf.Clamp01(preferredMaxDistance / Mathf.Max(1f, DistanceToPlayer)));

            if (DistanceToPlayer < preferredMinDistance)
            {
                var away = transform.position + (transform.position - _player.position).normalized * 4f;
                MoveToward(away, stalkSpeed, delta, 0.5f);
            }
            else
            {
                MoveToward(desired, stalkSpeed, delta, 1.2f);
            }

            // Losing sight for long enough ends the stalk rather than looping forever.
            var giveUpSeconds = profile != null ? profile.stalkGiveUpSeconds : 6f;
            if (!_playerVisible && Time.time - _lastSeenPlayerTime > giveUpSeconds)
                TransitionTo(StalkerState.Retreat);
        }

        void TickLure(float delta)
        {
            if (MoveToward(_destination, stalkSpeed * 0.9f, delta, arriveDistance))
                Pause(3.5f);
            if (_stateTime > 14f) TransitionTo(StalkerState.Retreat);
        }

        void TickEncounter(float delta)
        {
            if (_player == null || profile == null)
            {
                TransitionTo(StalkerState.Retreat);
                return;
            }

            // Authored encounter: hold at the profile's confront distance, then withdraw on schedule.
            var confrontPosition = _player.position - transform.forward * profile.confrontDistance;
            MoveToward(confrontPosition, approachSpeed, delta, 0.6f);
            FaceTarget(_player.position, delta, 3f);

            if (_stateTime > profile.encounterHoldSeconds)
                TransitionTo(StalkerState.Retreat);
        }

        void TickRetreat(float delta)
        {
            if (_patrolRoute.Count > 0)
                MoveToward(_patrolRoute[_patrolIndex % _patrolRoute.Count].position, patrolSpeed, delta, arriveDistance);
            else
                transform.position += -transform.forward * patrolSpeed * delta;

            if (_stateTime > 8f) TransitionTo(StalkerState.Patrol);
        }

        bool MoveToward(Vector3 target, float speed, float delta, float arrive)
        {
            var flatTarget = new Vector3(target.x, transform.position.y, target.z);
            var distance = Vector3.Distance(transform.position, flatTarget);
            if (distance <= Mathf.Max(arrive, 0.05f)) return true;

            var direction = (flatTarget - transform.position).normalized;
            transform.position += direction * speed * delta;
            FaceTarget(flatTarget, delta, 1f);
            MovementIntent?.Invoke(direction);
            return false;
        }

        void FaceTarget(Vector3 target, float delta, float weight)
        {
            var flat = new Vector3(target.x, transform.position.y, target.z);
            var toTarget = flat - transform.position;
            if (toTarget.sqrMagnitude < 0.0004f) return;

            var desired = Quaternion.LookRotation(toTarget, Vector3.up);
            transform.rotation = Quaternion.RotateTowards(transform.rotation, desired,
                turnSpeedDegrees * weight * delta);
        }

        void Pause(float seconds) => _stateCooldown = seconds;

        void TransitionTo(StalkerState next)
        {
            if (_state == next) return;

            var previous = _state;
            OnExit(previous);
            _state = next;
            _stateTime = 0f;
            OnEnter(next);

            StateChanged?.Invoke(previous, next);
            if (GameLog.IsEnabled(GameLog.Channel.AI))
                GameLog.Info(GameLog.Channel.AI, $"{entityId}: {previous} → {next}");
        }

        void OnEnter(StalkerState state)
        {
            switch (state)
            {
                case StalkerState.Investigate:
                case StalkerState.Lure:
                    // Destination is set by the caller before transitioning.
                    break;
                case StalkerState.Stalk:
                    _stateCooldown = reacquireCooldown * 0.5f;
                    break;
                case StalkerState.Encounter:
                    _stateCooldown = 0f;
                    break;
                case StalkerState.Retreat:
                    _stateCooldown = 4f;
                    break;
            }
        }

        void OnExit(StalkerState state) { }

        /// <summary>Sends the entity to investigate a noise or a radio anomaly cue.</summary>
        public void Investigate(Vector3 position, string reason)
        {
            _destination = position;
            if (GameLog.IsEnabled(GameLog.Channel.AI))
                GameLog.Info(GameLog.Channel.AI, $"{entityId} investigating ({reason}) at {position}");
            TransitionTo(StalkerState.Investigate);
        }

        /// <summary>Authored lure: moves to a visible position and waits, letting the player see it.</summary>
        public void Lure(Vector3 position)
        {
            _destination = position;
            TransitionTo(StalkerState.Lure);
        }

        /// <summary>Starts the authored encounter beat. Only the Encounter Director calls this.</summary>
        public bool BeginEncounter()
        {
            if (_stateCooldown > 0f) return false;
            if (profile == null || _player == null) return false;
            if (DistanceToPlayer > profile.encounterTriggerDistance) return false;

            TransitionTo(StalkerState.Encounter);
            return true;
        }

        /// <summary>Traversal over an authored nav link (gives the entity believable long-distance movement).</summary>
        public bool BeginLinkTraversal(string linkId)
        {
            for (var i = 0; i < _links.Count; i++)
            {
                var link = _links[i];
                if (link == null || link.linkId != linkId) continue;
                _activeLink = link;
                _usingLink = true;
                _linkProgress = 0f;
                return true;
            }
            return false;
        }

        void UpdateLinkTraversal(float delta)
        {
            if (_activeLink == null)
            {
                _usingLink = false;
                return;
            }

            _linkProgress += delta / Mathf.Max(0.15f, _activeLink.traversalSeconds);
            transform.position = Vector3.Lerp(_activeLink.entry.position, _activeLink.exit.position,
                Mathf.SmoothStep(0f, 1f, Mathf.Clamp01(_linkProgress)));

            if (_linkProgress < 1f) return;
            _usingLink = false;
            _activeLink = null;
        }

        void OnDrawGizmosSelected()
        {
            Gizmos.color = new Color(0.8f, 0.2f, 0.35f, 0.6f);
            Gizmos.DrawWireSphere(transform.position, 0.6f);
            var origin = eye != null ? eye.position : transform.position;
            Gizmos.DrawRay(origin, (eye != null ? eye.forward : transform.forward) * sightRange);
        }
    }
}
