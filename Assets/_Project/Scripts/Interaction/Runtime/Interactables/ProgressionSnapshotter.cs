// Chhalawa.Interaction — assembles a complete save document from the live game.
using System;
using Chhalawa.Core;
using Chhalawa.Save;
using UnityEngine;

namespace Chhalawa.Interaction.Interactables
{
    /// <summary>
    /// Builds a complete <see cref="SaveGameData"/> from the live game. Registered by the bootstrap;
    /// checkpoint interactables and the autosave path both use it.
    /// </summary>
    public sealed class ProgressionSnapshotter : MonoBehaviour, IGameService
    {
        [SerializeField] Transform playerTransform;
        [SerializeField] string gameVersionFallback = "0.1.0-foundation";

        SaveGameData _lastCaptured;

        public void OnServicesReady()
        {
            if (playerTransform == null)
            {
                var player = GameObject.FindGameObjectWithTag("Player");
                if (player != null) playerTransform = player.transform;
            }
        }

        public void BindPlayer(Transform player) => playerTransform = player;

        /// <summary>Snapshot of current progression. Never returns null.</summary>
        public SaveGameData Capture()
        {
            var data = _lastCaptured?.Clone() ?? new SaveGameData();

            if (playerTransform != null)
            {
                data.player.positionX = playerTransform.position.x;
                data.player.positionY = playerTransform.position.y;
                data.player.positionZ = playerTransform.position.z;
                data.player.yaw = playerTransform.eulerAngles.y;
            }

            if (string.IsNullOrEmpty(data.gameVersion)) data.gameVersion = gameVersionFallback;
            return data;
        }

        /// <summary>Transfers the last loaded save so subsequent captures extend it rather than reset it.</summary>
        public void Prime(SaveGameData data)
        {
            _lastCaptured = data?.Clone();
        }

        public SaveGameData LastCaptured => _lastCaptured;
    }
}
