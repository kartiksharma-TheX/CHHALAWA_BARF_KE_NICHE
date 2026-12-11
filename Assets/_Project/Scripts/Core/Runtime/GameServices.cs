// Chhalawa.Core — GameServices
// Explicit service ownership: one registry, no static singletons scattered through gameplay code.
using System;
using System.Collections.Generic;

namespace Chhalawa.Core
{
    /// <summary>Marker for long-lived runtime services resolved through <see cref="GameServices"/>.</summary>
    public interface IGameService
    {
        /// <summary>Called by the bootstrap once every service has been registered.</summary>
        void OnServicesReady();
    }

    /// <summary>
    /// Typed service registry. The bootstrap owns creation order; gameplay asks for interfaces and
    /// never reaches for <c>FindObjectOfType</c> or static globals.
    /// </summary>
    public sealed class GameServices : IDisposable
    {
        static GameServices s_instance;

        public static GameServices Instance => s_instance ??= new GameServices();

        readonly Dictionary<Type, IGameService> _services = new Dictionary<Type, IGameService>(32);
        readonly List<Type> _registrationOrder = new List<Type>(32);
        bool _ready;
        bool _disposed;

        public bool IsReady => _ready;
        public int Count => _services.Count;

        /// <summary>Registers a service under both its concrete type and every interface it implements.</summary>
        public void Register<T>(T service) where T : class, IGameService
        {
            if (service == null) throw new ArgumentNullException(nameof(service));
            if (_disposed) throw new ObjectDisposedException(nameof(GameServices));
            if (_ready)
                throw new InvalidOperationException(
                    $"Cannot register '{typeof(T).Name}' after services are ready. Register in bootstrap order.");

            var concrete = typeof(T);
            if (_services.ContainsKey(concrete))
                throw new InvalidOperationException($"Service '{concrete.Name}' is already registered.");

            _services[concrete] = service;
            _registrationOrder.Add(concrete);

            foreach (var iface in concrete.GetInterfaces())
            {
                if (iface == typeof(IGameService) || iface == typeof(IDisposable)) continue;
                if (!_services.ContainsKey(iface)) _services[iface] = service;
            }
        }

        public T Get<T>() where T : class, IGameService
        {
            if (TryGet<T>(out var service)) return service;
            throw new ServiceNotFoundException(typeof(T));
        }

        public bool TryGet<T>(out T service) where T : class, IGameService
        {
            if (_services.TryGetValue(typeof(T), out var found))
            {
                service = (T)found;
                return true;
            }

            service = null;
            return false;
        }

        public bool IsRegistered<T>() where T : class, IGameService => _services.ContainsKey(typeof(T));

        /// <summary>Hands every registered service its <see cref="IGameService.OnServicesReady"/> callback.</summary>
        public void MarkReady()
        {
            if (_ready) return;
            _ready = true;
            for (var i = 0; i < _registrationOrder.Count; i++)
            {
                // A service may have been overwritten by an interface registration; fetch concrete type.
                if (!_services.TryGetValue(_registrationOrder[i], out var service)) continue;
                try
                {
                    service.OnServicesReady();
                }
                catch (Exception error)
                {
                    GameLog.Error(GameLog.Channel.Core, $"OnServicesReady failed for {service.GetType().Name}: {error}");
                }
            }
        }

        /// <summary>Disposes services in reverse registration order. Never throws.</summary>
        public void Dispose()
        {
            if (_disposed) return;
            _disposed = true;
            _ready = false;

            for (var i = _registrationOrder.Count - 1; i >= 0; i--)
            {
                if (!_services.TryGetValue(_registrationOrder[i], out var service)) continue;
                if (service is IDisposable disposable)
                {
                    try { disposable.Dispose(); }
                    catch (Exception error) { GameLog.Error(GameLog.Channel.Core, $"Dispose failed for {service.GetType().Name}: {error}"); }
                }
            }

            _services.Clear();
            _registrationOrder.Clear();
            if (ReferenceEquals(s_instance, this)) s_instance = null;
        }

        /// <summary>Forces the next <see cref="Instance"/> access to build a fresh registry (play-mode re-entry, tests).</summary>
        public static void ResetInstance()
        {
            s_instance?.Dispose();
            s_instance = null;
        }
    }

    public sealed class ServiceNotFoundException : Exception
    {
        public ServiceNotFoundException(Type type)
            : base($"Service '{type.FullName}' is not registered. Register it in GameBootstrap before use.")
        {
            ServiceType = type;
        }

        public Type ServiceType { get; }
    }
}
