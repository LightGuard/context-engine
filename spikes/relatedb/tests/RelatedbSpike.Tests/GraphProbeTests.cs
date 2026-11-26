using RelatedbSpike.Core;

namespace RelatedbSpike.Tests;

public class GraphProbeTests
{
    [Test]
    public async Task ProbeWritesAndReadsThroughTheGraphStorePort()
    {
        var store = new RecordingGraphStore();
        var probe = new GraphProbe(store);

        var answer = await probe.RunAsync();

        await Assert.That(answer).IsEqualTo(42L);
        await Assert.That(store.ExecuteCount).IsEqualTo(1);
        await Assert.That(store.QueryCount).IsEqualTo(1);
    }

    [Test]
    public async Task ProbeDoesNotQueryAfterAWriteFailure()
    {
        var store = new RecordingGraphStore(new InvalidOperationException("write failed"));
        var probe = new GraphProbe(store);

        await Assert.That(() => probe.RunAsync()).Throws<InvalidOperationException>();
        await Assert.That(store.ExecuteCount).IsEqualTo(1);
        await Assert.That(store.QueryCount).IsEqualTo(0);
    }

    private sealed class RecordingGraphStore(Exception? writeFailure = null) : IGraphStore
    {
        public int ExecuteCount { get; private set; }

        public int QueryCount { get; private set; }

        public Task ExecuteAsync(string cypher, CancellationToken cancellationToken = default)
        {
            ExecuteCount++;
            return writeFailure is null
                ? Task.CompletedTask
                : Task.FromException(writeFailure);
        }

        public Task<long> QueryInt64Async(string cypher, CancellationToken cancellationToken = default)
        {
            QueryCount++;
            return Task.FromResult(42L);
        }
    }
}
