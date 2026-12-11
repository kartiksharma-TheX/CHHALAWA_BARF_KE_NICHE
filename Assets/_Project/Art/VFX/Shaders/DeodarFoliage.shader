// Chhalawa/Environment/DeodarFoliage — wind vertex animation, alpha-tested needles, LOD friendly.
// Two-sided, cutout foliage with per-vertex wind phase from UV2.y (authored in the import pipeline).
Shader "Chhalawa/Environment/DeodarFoliage"
{
    Properties
    {
        _BaseMap ("Foliage Albedo (RGBA)", 2D) = "white" {}
        _BaseColor ("Tint", Color) = (0.18, 0.26, 0.21, 1)
        _AlphaCutoff ("Alpha Cutoff", Range(0, 1)) = 0.42
        _Roughness ("Roughness", Range(0, 1)) = 0.85
        _SnowCoverage ("Snow Coverage", Range(0, 1)) = 0.65
        _SnowColor ("Snow Color", Color) = (0.93, 0.95, 0.99, 1)
        _WindAmplitude ("Wind Amplitude", Range(0, 1)) = 0.22
        _WindFrequency ("Wind Frequency", Range(0, 6)) = 1.7
        _Translucency ("Translucency", Range(0, 1)) = 0.35
        _Cull ("Cull", Float) = 0
    }

    SubShader
    {
        Tags
        {
            "RenderType" = "TransparentCutout"
            "RenderPipeline" = "UniversalPipeline"
            "Queue" = "AlphaTest"
        }

        Pass
        {
            Name "ForwardLit"
            Tags { "LightMode" = "UniversalForward" }

            Cull [_Cull]
            ZWrite On
            AlphaToMask On

            HLSLPROGRAM
            #pragma target 3.5
            #pragma vertex FoliageVertex
            #pragma fragment FoliageFragment
            #pragma multi_compile _ _MAIN_LIGHT_SHADOWS _MAIN_LIGHT_SHADOWS_CASCADE
            #pragma multi_compile _ _ADDITIONAL_LIGHTS
            #pragma multi_compile_fragment _ _SHADOWS_SOFT
            #pragma multi_compile_fog
            #pragma multi_compile_instancing
            #pragma shader_feature_local _SNOW_ON_BRANCHES

            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Lighting.hlsl"

            TEXTURE2D(_BaseMap); SAMPLER(sampler_BaseMap);

            CBUFFER_START(UnityPerMaterial)
                float4 _BaseMap_ST;
                float4 _BaseColor;
                float4 _SnowColor;
                float _AlphaCutoff;
                float _Roughness;
                float _SnowCoverage;
                float _WindAmplitude;
                float _WindFrequency;
                float _Translucency;
                float _Cull;
            CBUFFER_END

            float _SnowAccumulation;
            float _WindIntensity;
            float4 _WindDirection;

            struct Attributes
            {
                float4 positionOS : POSITION;
                float3 normalOS : NORMAL;
                float2 uv : TEXCOORD0;
                float2 windPhase : TEXCOORD1;   // x = height weight 0..1, y = phase offset
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                float2 uv : TEXCOORD0;
                float3 positionWS : TEXCOORD1;
                float3 normalWS : TEXCOORD2;
                float snowAmount : TEXCOORD3;
                float fogFactor : TEXCOORD4;
                UNITY_VERTEX_INPUT_INSTANCE_ID
                UNITY_VERTEX_OUTPUT_STEREO
            };

            float3 WindOffset(float3 positionWS, float heightWeight, float phase)
            {
                float time = _Time.y * _WindFrequency;
                float gust = sin(time + phase + positionWS.x * 0.32 + positionWS.z * 0.27);
                float flutter = sin(time * 2.7 + phase * 3.1) * 0.35;
                float sway = (gust + flutter) * _WindAmplitude * _WindIntensity * heightWeight;
                float3 direction = normalize(float3(_WindDirection.x, 0.15, _WindDirection.z));
                return direction * sway;
            }

            Varyings FoliageVertex(Attributes input)
            {
                Varyings output = (Varyings)0;
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_TRANSFER_INSTANCE_ID(input, output);
                UNITY_INITIALIZE_VERTEX_OUTPUT_STEREO(output);

                float3 positionWS = TransformObjectToWorld(input.positionOS.xyz);
                positionWS += WindOffset(positionWS, input.windPhase.x, input.windPhase.y);

                output.positionWS = positionWS;
                output.positionCS = TransformWorldToHClip(positionWS);
                output.normalWS = TransformObjectToWorldNormal(input.normalOS);
                output.uv = TRANSFORM_TEX(input.uv, _BaseMap);
                // Upward-facing foliage catches more snow.
                output.snowAmount = saturate(dot(normalize(output.normalWS), float3(0, 1, 0))) * _SnowCoverage * _SnowAccumulation;
                output.fogFactor = ComputeFogFactor(output.positionCS.z);
                return output;
            }

            half4 FoliageFragment(Varyings input) : SV_Target
            {
                UNITY_SETUP_INSTANCE_ID(input);

                half4 sample = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, input.uv);
                clip(sample.a - _AlphaCutoff);

                float3 albedo = sample.rgb * _BaseColor.rgb;
                albedo = lerp(albedo, _SnowColor.rgb, saturate(input.snowAmount));

                InputData lighting = (InputData)0;
                lighting.positionWS = input.positionWS;
                lighting.normalWS = normalize(input.normalWS);
                lighting.viewDirectionWS = GetWorldSpaceNormalizeViewDir(input.positionWS);
                lighting.shadowCoord = TransformWorldToShadowCoord(input.positionWS);
                lighting.fogCoord = input.fogFactor;
                lighting.bakedGI = SampleSH(lighting.normalWS);
                lighting.shadowMask = half4(1, 1, 1, 1);

                SurfaceData surface = (SurfaceData)0;
                surface.albedo = albedo;
                surface.metallic = 0;
                surface.specular = 0;
                surface.smoothness = 1.0 - _Roughness;
                surface.normalTS = float3(0, 0, 1);
                surface.occlusion = 1;
                surface.alpha = 1;
                surface.clearCoatMask = 0;
                surface.clearCoatSmoothness = 0;

                half4 color = UniversalFragmentPBR(lighting, surface);

                // Backlit needles glow slightly when the sun is behind them.
                Light mainLight = GetMainLight(lighting.shadowCoord);
                float backlight = saturate(dot(-lighting.viewDirectionWS, mainLight.direction));
                color.rgb += albedo * mainLight.color.rgb * backlight * _Translucency * 0.5;

                color.rgb = MixFog(color.rgb, lighting.fogCoord);
                return color;
            }
            ENDHLSL
        }

        Pass
        {
            Name "ShadowCaster"
            Tags { "LightMode" = "ShadowCaster" }
            ZWrite On
            ZTest LEqual
            ColorMask 0
            Cull [_Cull]
            AlphaToMask On

            HLSLPROGRAM
            #pragma target 3.5
            #pragma vertex ShadowVertex
            #pragma fragment ShadowFragment
            #include "Packages/com.unity.render-pipelines.universal/Shaders/ShadowCasterPass.hlsl"

            TEXTURE2D(_BaseMap); SAMPLER(sampler_BaseMap);
            float _AlphaCutoff;

            Varyings ShadowVertex(Attributes input) { return ShadowPassVertex(input); }
            half4 ShadowFragment(Varyings input) : SV_Target { return 0; }
            ENDHLSL
        }

        Pass
        {
            Name "DepthOnly"
            Tags { "LightMode" = "DepthOnly" }
            ZWrite On
            ColorMask R
            Cull [_Cull]

            HLSLPROGRAM
            #pragma target 3.5
            #pragma vertex DepthVertex
            #pragma fragment DepthFragment
            #include "Packages/com.unity.render-pipelines.universal/Shaders/DepthOnlyPass.hlsl"

            Varyings DepthVertex(Attributes input) { return DepthOnlyVertex(input); }
            half4 DepthFragment(Varyings input) : SV_Target { return 0; }
            ENDHLSL
        }
    }

    Fallback "Universal Render Pipeline/Lit"
}
