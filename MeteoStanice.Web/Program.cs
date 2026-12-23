using System.Globalization;
using MeteoStanice.Web.Components;
using MeteoStanice.Web.Options;
using MeteoStanice.Web.Services;

var builder = WebApplication.CreateBuilder(args);

// Cisla a data v cestine (desetinna carka). SVG a CSS cisla se formatuji invariantne (Measures.Inv).
CultureInfo czech = CultureInfo.GetCultureInfo("cs-CZ");
CultureInfo.DefaultThreadCurrentCulture = czech;
CultureInfo.DefaultThreadCurrentUICulture = czech;

builder.Services.Configure<WebOptions>(builder.Configuration.GetSection(WebOptions.Section));
string apiBaseUrl = builder.Configuration.GetSection(WebOptions.Section).GetValue<string>(nameof(WebOptions.ApiBaseUrl))
                    ?? new WebOptions().ApiBaseUrl;
if (!apiBaseUrl.EndsWith('/'))
{
    apiBaseUrl += "/";
}

builder.Services.AddHttpClient<MeteoApiClient>(client =>
{
    client.BaseAddress = new Uri(apiBaseUrl);
    // Vyhodnoceni mesicniho obdobi muze trvat desitky sekund.
    client.Timeout = TimeSpan.FromMinutes(3);
});
builder.Services.AddSingleton<TimeDisplay>();
builder.Services.AddSingleton<LiveUpdates>();
builder.Services.AddHostedService(provider => provider.GetRequiredService<LiveUpdates>());

builder.Services.AddRazorComponents()
    .AddInteractiveServerComponents();

var app = builder.Build();

if (!app.Environment.IsDevelopment())
{
    app.UseExceptionHandler("/Error", createScopeForErrors: true);
}

// Ukazka bezi v lokalni siti po HTTP, presmerovani na HTTPS ani HSTS se nepouziva.
app.UseAntiforgery();

app.MapStaticAssets();
app.MapRazorComponents<App>()
    .AddInteractiveServerRenderMode();

app.Run();
