// G2 — evidence/clue gate.
//
// The chapter's story is carried by objects: the ledger, the radio, the tag in the hollow tree, the
// shrine jar. Before this suite existed, an evidence container could open and record nothing — the
// clue list in the save file could only ever be empty, and every dialogue gate reading a clue was
// permanently shut. These tests pin the contract that was missing.
//
// ClueService is a MonoBehaviour, so `Start`/`OnServicesReady` never runs here; the catalogue is
// bound explicitly and discovered through the public API, exactly as EvidenceBinder does at runtime.
using Chhalawa.Core.Progression;
using Chhalawa.Interaction;
using NUnit.Framework;

namespace Chhalawa.Tests.EditMode
{
    public sealed class ClueFlowTests
    {
        static ClueDefinition Clue(string id, string grantsFlag = null, params string[] requires) =>
            new ClueDefinition
            {
                Id = id,
                TitleKey = $"clue.{id}.title",
                BodyKey = $"clue.{id}.body",
                Category = ClueCategory.Document,
                GrantsFlag = grantsFlag,
                Requires = requires ?? new string[0]
            };

        /// <summary>The real chapter-one catalogue shape: a starter clue and two that follow it.</summary>
        static ClueService Service(out ProgressionState progression)
        {
            progression = new ProgressionState();
            var service = new ClueService();
            service.SetCatalogueForTests(new[]
            {
                Clue("clue.dhaba.ledger", "flag.ch01.ledger_read"),
                Clue("clue.radio.tag", "flag.ch01.tag_found", "clue.dhaba.ledger"),
                Clue("clue.mansion.jar", "flag.ch01.jar_found", "clue.radio.tag")
            });
            service.Bind(progression);
            return service;
        }

        [Test]
        public void DiscoveringAClueRecordsItInProgression()
        {
            var service = Service(out var progression);

            Assert.IsTrue(service.Discover("clue.dhaba.ledger"), "A first discovery must report success.");
            Assert.IsTrue(progression.HasClue("clue.dhaba.ledger"),
                "The clue must land in progression, which is what the save file serialises.");
            Assert.AreEqual(1, progression.Clues.Count);
        }

        [Test]
        public void DiscoveringTheSameClueTwiceIsANoOp()
        {
            var service = Service(out var progression);
            service.Discover("clue.dhaba.ledger");

            Assert.IsFalse(service.Discover("clue.dhaba.ledger"),
                "Re-opening a drawer must not report a new discovery.");
            Assert.AreEqual(1, progression.Clues.Count, "and must not duplicate the entry.");
        }

        [Test]
        public void DiscoveringAClueSetsItsGrantedFlag()
        {
            var service = Service(out var progression);
            service.Discover("clue.dhaba.ledger");

            Assert.IsTrue(progression.HasFlag("flag.ch01.ledger_read"),
                "Dialogue and inventory gates read flags, so a clue has to grant one.");
        }

        [Test]
        public void AClueWithAMissingPrerequisiteIsRefused()
        {
            var service = Service(out var progression);

            Assert.IsFalse(service.IsAvailable("clue.radio.tag"), "The tag needs the ledger first.");
            Assert.IsFalse(service.Discover("clue.radio.tag"), "Discovery must refuse, not queue.");
            Assert.IsFalse(progression.HasClue("clue.radio.tag"),
                "A refused clue must not appear in progression.");
            Assert.IsFalse(progression.HasFlag("flag.ch01.tag_found"),
                "and must not hand out its flag either.");
        }

        [Test]
        public void PrerequisiteOrderUnlocksTheChain()
        {
            var service = Service(out var progression);

            Assert.IsFalse(service.Discover("clue.mansion.jar"));
            Assert.IsTrue(service.Discover("clue.dhaba.ledger"));
            Assert.IsTrue(service.Discover("clue.radio.tag"), "The tag opens once the ledger is known.");
            Assert.IsTrue(service.Discover("clue.mansion.jar"), "and the jar opens once the tag is known.");
            Assert.AreEqual(3, progression.Clues.Count);
        }

        [Test]
        public void UnknownClueIdIsRefusedRatherThanInvented()
        {
            var service = Service(out var progression);

            Assert.IsFalse(service.Discover("clue.never.authored"),
                "A typo'd id must fail loudly instead of creating story progress.");
            Assert.AreEqual(0, progression.Clues.Count);
        }

        [Test]
        public void DiscoveryIsAnnouncedExactlyOnce()
        {
            var service = Service(out _);
            var announced = 0;
            service.ClueDiscovered += _ => announced++;

            service.Discover("clue.dhaba.ledger");
            service.Discover("clue.dhaba.ledger");

            Assert.AreEqual(1, announced, "The HUD must not flash twice for one clue.");
        }

        [Test]
        public void CompletionTracksTheCatalogue()
        {
            var service = Service(out _);
            Assert.AreEqual(0f, service.CompletionFraction(), 1e-4f);

            service.Discover("clue.dhaba.ledger");
            Assert.AreEqual(1f / 3f, service.CompletionFraction(), 1e-4f,
                "One of three authored clues.");

            service.Discover("clue.radio.tag");
            service.Discover("clue.mansion.jar");
            Assert.AreEqual(1f, service.CompletionFraction(), 1e-4f);
        }
    }
}
