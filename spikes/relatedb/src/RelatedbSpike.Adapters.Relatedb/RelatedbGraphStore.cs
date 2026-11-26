using Relate.Net;
using RelatedbSpike.Core;

namespace RelatedbSpike.Adapters.Relatedb;

public sealed class RelatedbGraphStore : IGraphStore, IAsyncDisposable
{
    private readonly RelateDatabase _database;
    private readonly RelateConnection _connection;

    public RelatedbGraphStore()
    {
        _database = RelateDatabase.OpenInMemory();
        try
        {
            _connection = _database.Connect();
        }
        catch
        {
            _database.Dispose();
            throw;
        }
    }

    public async Task ExecuteAsync(string cypher, CancellationToken cancellationToken = default)
    {
        await _connection.QueryAsync(cypher, cancellationToken: cancellationToken).ConfigureAwait(false);
    }

    public async Task<long> QueryInt64Async(string cypher, CancellationToken cancellationToken = default)
    {
        var result = await _connection.QueryAsync(cypher, cancellationToken: cancellationToken).ConfigureAwait(false);
        return result.Scalar<long>();
    }

    public async ValueTask DisposeAsync()
    {
        try
        {
            await _connection.DisposeAsync().ConfigureAwait(false);
        }
        finally
        {
            await _database.DisposeAsync().ConfigureAwait(false);
        }
    }
}
