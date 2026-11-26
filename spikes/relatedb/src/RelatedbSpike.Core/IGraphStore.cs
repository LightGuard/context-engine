namespace RelatedbSpike.Core;

public interface IGraphStore
{
    Task ExecuteAsync(string cypher, CancellationToken cancellationToken = default);

    Task<long> QueryInt64Async(string cypher, CancellationToken cancellationToken = default);
}
