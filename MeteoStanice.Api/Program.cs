using MeteoStanice.Analysis;
using MeteoStanice.Api.Hubs;
using MeteoStanice.Api.Services;
using MeteoStanice.Data;
using MeteoStanice.Quality;
using Microsoft.EntityFrameworkCore;
using Microsoft.AspNetCore.RateLimiting;

var builder = WebApplication.CreateBuilder(args);

// appsettings.Local.json (neverzovany) nese lokalni tajne hodnoty, napr. heslo k databazi.
// Promenne prostredi (Docker, NAS) maji prednost pred vsemi JSON soubory.
builder.Configuration
    .AddJsonFile("appsettings.Local.json", optional: true, reloadOnChange: true)
    .AddEnvironmentVariables();

string connectionString = builder.Configuration.GetConnectionString("MeteoDatabase")
    ?? throw new InvalidOperationException("Connection string 'MeteoDatabase' is not configured.");

builder.Services.AddDbContext<MeteoDbContext>(options =>
    options.UseNpgsql(
        connectionString,
        npgsqlOptions => npgsqlOptions.MigrationsAssembly(typeof(MeteoDbContext).Assembly.FullName)));
builder.Services.AddScoped<MeasurementQualityService>();
builder.Services.AddScoped<StationRegistrationService>();
builder.Services.AddScoped<SensorSampleAggregationService>();
builder.Services.AddHostedService<SensorSampleAggregationWorker>();
builder.Services.AddSingleton<AvailabilityWorker>();
builder.Services.AddHostedService(provider => provider.GetRequiredService<AvailabilityWorker>());
// Vyhodnoceni dat za obdobi (GET /api/analysis): sdileny model D6 se nacte pri prvnim vypoctu skore.
string modelFolder = builder.Configuration["Analysis:ModelFolder"]
    ?? Path.Combine(AppContext.BaseDirectory, "Models", "iforest_v1");
builder.Services.AddSingleton(_ => IsolationForestModel.Load(modelFolder));
builder.Services.AddSingleton<PeriodAnalyzer>();
builder.Services.AddScoped<PeriodAnalysisService>();
builder.Services.AddControllers();
builder.Services.AddRateLimiter(options =>
{
    options.RejectionStatusCode = StatusCodes.Status429TooManyRequests;
    options.AddFixedWindowLimiter("journal", limiter =>
    {
        limiter.PermitLimit = 10;
        limiter.Window = TimeSpan.FromMinutes(1);
        limiter.QueueLimit = 0;
    });
});
builder.Services.AddEndpointsApiExplorer();
builder.Services.AddSwaggerGen();
builder.Services.AddSignalR();
builder.Services.AddCors(options =>
{
    options.AddPolicy("Dashboard", policy =>
    {
        policy
            .AllowAnyHeader()
            .AllowAnyMethod()
            .AllowCredentials()
            .SetIsOriginAllowed(_ => true);
    });
});

var app = builder.Build();

using (IServiceScope scope = app.Services.CreateScope())
{
    ILogger<Program> logger = scope.ServiceProvider.GetRequiredService<ILogger<Program>>();
    MeteoDbContext dbContext = scope.ServiceProvider.GetRequiredService<MeteoDbContext>();
    string[] pendingMigrations = dbContext.Database.GetPendingMigrations().ToArray();
    string[] appliedMigrations = dbContext.Database.GetAppliedMigrations().ToArray();
    logger.LogInformation(
        "Database migrations before startup migrate: applied={AppliedCount}, pending={PendingCount}, pendingList={PendingMigrations}",
        appliedMigrations.Length,
        pendingMigrations.Length,
        string.Join(", ", pendingMigrations));

    dbContext.Database.Migrate();

    appliedMigrations = dbContext.Database.GetAppliedMigrations().ToArray();
    logger.LogInformation("Database migrations after startup migrate: applied={AppliedCount}", appliedMigrations.Length);
}

app.UseSwagger();
app.UseSwaggerUI(options =>
{
    options.RoutePrefix = "swagger";
    options.SwaggerEndpoint("/swagger/v1/swagger.json", "MeteoStanice API v1");
});

app.UseCors("Dashboard");
app.UseRateLimiter();
app.UseAuthorization();
app.MapGet("/", () => Results.Redirect("/swagger")).ExcludeFromDescription();
app.MapGet("/api", () => Results.Ok(new
{
    status = "ok",
    service = "MeteoStanice.Api",
    timeUtc = DateTimeOffset.UtcNow
}));
app.MapGet("/api/stations/availability", (AvailabilityWorker worker) => worker.Current);
app.MapControllers();
app.MapHub<MeteoHub>("/hubs/meteo");

app.Run();
