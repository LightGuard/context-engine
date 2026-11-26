namespace RelatedbSpike.Core;

public sealed class GraphProbe
{
    private readonly IGraphStore _graphStore;

    public GraphProbe(IGraphStore graphStore)
    {
        ArgumentNullException.ThrowIfNull(graphStore);
        _graphStore = graphStore;
    }

    public async Task<long> RunAsync(CancellationToken cancellationToken = default)
    {
        await _graphStore.ExecuteAsync(
            "CREATE (:FeasibilityProbe { value: 41 })",
            cancellationToken).ConfigureAwait(false);

        return await _graphStore.QueryInt64Async(
            "MATCH (probe:FeasibilityProbe) RETURN probe.value + 1 AS answer",
            cancellationToken).ConfigureAwait(false);
    }
}
