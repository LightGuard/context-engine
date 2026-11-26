using ArchUnitNET.Domain;
using ArchUnitNET.Loader;
using ArchUnitNET.Fluent;
using Relate.Net;
using RelatedbSpike.Adapters.Relatedb;
using RelatedbSpike.Core;
using static ArchUnitNET.Fluent.ArchRuleDefinition;

namespace RelatedbSpike.Tests;

public class ArchitectureTests
{
    private static readonly Architecture Architecture = new ArchLoader()
        .LoadAssemblies(
            typeof(GraphProbe).Assembly,
            typeof(RelatedbGraphStore).Assembly,
            typeof(RelateDatabase).Assembly,
            typeof(ArchitectureTests).Assembly)
        .Build();
    private static readonly IObjectProvider<IType> CoreTypes =
        Types().That().ResideInAssembly(typeof(GraphProbe).Assembly).As("Core");
    private static readonly IObjectProvider<IType> AdapterTypes =
        Types().That().ResideInAssembly(typeof(RelatedbGraphStore).Assembly).As("Relatedb adapter");
    private static readonly IObjectProvider<IType> RelatedbTypes =
        Types().That().ResideInAssembly(typeof(RelateDatabase).Assembly).As("Relatedb client");
    private static readonly IObjectProvider<IType> ViolatingCoreTypes =
        Types().That().HaveFullName(typeof(ViolatingCoreFixture).FullName!).As("violating core fixture");

    [Test]
    public async Task ArchitectureLoadsAllBoundaryAssemblies()
    {
        await Assert.That(CoreTypes.GetObjects(Architecture).Any()).IsTrue();
        await Assert.That(AdapterTypes.GetObjects(Architecture).Any()).IsTrue();
        await Assert.That(RelatedbTypes.GetObjects(Architecture).Any()).IsTrue();
    }

    [Test]
    public async Task CoreDoesNotDependOnTheRelatedbAdapter()
    {
        IArchRule rule = Types().That().Are(CoreTypes).Should().NotDependOnAny(AdapterTypes);

        await Assert.That(rule.HasNoViolations(Architecture)).IsTrue();
    }

    [Test]
    public async Task CoreDoesNotDependOnTheRelatedbClient()
    {
        IArchRule rule = Types().That().Are(CoreTypes).Should().NotDependOnAny(RelatedbTypes);

        await Assert.That(rule.HasNoViolations(Architecture)).IsTrue();
    }

    [Test]
    public async Task RelatedbAdapterDependsOnCorePorts()
    {
        IArchRule rule = Types().That().Are(AdapterTypes).Should().DependOnAny(CoreTypes);

        await Assert.That(rule.HasNoViolations(Architecture)).IsTrue();
    }

    [Test]
    public async Task CoreBoundaryRuleRejectsAViolatingFixture()
    {
        await Assert.That(ViolatingCoreTypes.GetObjects(Architecture).Any()).IsTrue();

        IArchRule rule = Types().That().Are(ViolatingCoreTypes).Should().NotDependOnAny(AdapterTypes);
        var violations = rule.Evaluate(Architecture)
            .Where(result => !result.Passed)
            .Select(result => result.Description)
            .ToArray();

        await Assert.That(rule.HasNoViolations(Architecture)).IsFalse();
        await Assert.That(
            violations.Any(description =>
                description.Contains(nameof(RelatedbGraphStore), StringComparison.Ordinal)))
            .IsTrue();
    }

    private sealed class ViolatingCoreFixture(RelatedbGraphStore graphStore)
    {
        public RelatedbGraphStore GraphStore { get; } = graphStore;
    }
}
