using Relate.Net;
using RelatedbSpike.Adapters.Relatedb;
using RelatedbSpike.Core;

namespace RelatedbSpike.Tests;

public class RelatedbIntegrationTests
{
    [Test]
    public async Task ProbeCreatesAndQueriesAnIsolatedRelatedbStore()
    {
        await using var store = new RelatedbGraphStore();
        var probe = new GraphProbe(store);

        var answer = await probe.RunAsync();

        await Assert.That(answer).IsEqualTo(42L);
    }

    [Test]
    public async Task InvalidCypherSurfacesARelateError()
    {
        await using var store = new RelatedbGraphStore();

        await Assert.That(() => store.ExecuteAsync("THIS IS NOT CYPHER")).Throws<RelateException>();
    }

    [Test]
    public async Task ScalarQueryRejectsAnEmptyResult()
    {
        await using var store = new RelatedbGraphStore();

        await Assert.That(
            () => store.QueryInt64Async("MATCH (missing:Missing) RETURN missing.value"))
            .Throws<InvalidOperationException>();
    }
}
