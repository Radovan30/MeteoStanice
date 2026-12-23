FROM mcr.microsoft.com/dotnet/sdk:10.0 AS build
WORKDIR /src

COPY ["MeteoStanice.Web/MeteoStanice.Web.csproj", "MeteoStanice.Web/"]
COPY ["MeteoStanice.Contracts/MeteoStanice.Contracts.csproj", "MeteoStanice.Contracts/"]
# Razor components are copied later, so the SDK cannot infer the Blazor assets during restore.
RUN dotnet restore "MeteoStanice.Web/MeteoStanice.Web.csproj" -p:RequiresAspNetWebAssets=true

COPY MeteoStanice.Contracts/ MeteoStanice.Contracts/
COPY MeteoStanice.Web/ MeteoStanice.Web/
RUN dotnet publish "MeteoStanice.Web/MeteoStanice.Web.csproj" -c Release -o /app/publish --no-restore -p:UseAppHost=false \
    && test -s /app/publish/wwwroot/_framework/blazor.web.js

FROM mcr.microsoft.com/dotnet/aspnet:10.0 AS runtime
WORKDIR /app
ENV ASPNETCORE_HTTP_PORTS=8080 \
    Web__ApiBaseUrl=http://api:8080/
EXPOSE 8080
COPY --from=build /app/publish .
USER $APP_UID
ENTRYPOINT ["dotnet", "MeteoStanice.Web.dll"]
